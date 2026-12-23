#!/usr/bin/env bash
# Portalı yerelde ayağa kaldırır. Hiçbir sır repoya yazılmaz: üretilen her şey
# .local/ altına, 600 izniyle gider ve .gitignore'dadır.
#
#   ./scripts/portal-local.sh up        kaldır (varsayılan)
#   ./scripts/portal-local.sh creds     AWS kimliklerini tazele, API'yi yeniden başlat
#   ./scripts/portal-local.sh agents    cluster'daki MCP agent'larına tünel aç
#   ./scripts/portal-local.sh status    ne çalışıyor, hangi uç ne dönüyor
#   ./scripts/portal-local.sh down      kapat
#
# Gereken: docker, aws, kubectl, VPN (cluster endpoint'i özel) ve geçerli SSO
# oturumu (`aws sso login --profile nebim-dev-admin`).
set -euo pipefail

cd "$(dirname "$0")/.."
REPO=$PWD
LOCAL=$REPO/.local
PORT=8088

# Portal secret'ı dev hesabındaki llm-server cluster'ında. Aktif kube context'e
# GÜVENMİYORUZ: prod'a bakıyor olabilirsin ve değiştirmek istemiyoruz.
CTX=${PORTAL_KUBE_CONTEXT:-arn:aws:eks:eu-central-1:212845026981:cluster/llm-server}
NS=mcp-llm-agent
COST_PROFILE=${COST_AWS_PROFILE:-nebim-prod}
# "etiket=profil" çiftleri: kaynak denetimi bu hesapları tarar.
ACCOUNTS=${IDLE_AWS_ACCOUNTS:-prod=nebim-prod,dev=nebim-dev-admin}

say()  { printf '  %s\n' "$*"; }
step() { printf '\n▸ %s\n' "$*"; }
die()  { printf '\n✗ %s\n' "$*" >&2; exit 1; }

# Kimlik dosyalarında kullanılan profiller: ACCOUNTS'un sağ tarafları + maliyet profili.
profiles() {
  { printf '%s\n' "$COST_PROFILE"
    printf '%s' "$ACCOUNTS" | tr ',' '\n' | sed 's/^[^=]*=//'
  } | sed '/^$/d' | sort -u
}

need_docker() {
  if docker info >/dev/null 2>&1; then return; fi
  step "Docker kapalı, açılıyor"
  open -a Docker 2>/dev/null || die "Docker açılamadı; elle başlat."
  for _ in $(seq 1 36); do
    sleep 5
    docker info >/dev/null 2>&1 && { say "hazır"; return; }
  done
  die "Docker 3 dakikada hazır olmadı."
}

write_creds() {
  mkdir -p "$LOCAL"; chmod 700 "$LOCAL"
  local out=$LOCAL/aws-creds.tmp
  : > "$out"; chmod 600 "$out"
  local p
  for p in $(profiles); do
    aws configure export-credentials --profile "$p" 2>/dev/null \
      | PROFILE="$p" python3 -c '
import json, os, sys
d = json.load(sys.stdin)
print("[%s]" % os.environ["PROFILE"])
print("aws_access_key_id=" + d["AccessKeyId"])
print("aws_secret_access_key=" + d["SecretAccessKey"])
if d.get("SessionToken"):
    print("aws_session_token=" + d["SessionToken"])
print()
' >> "$out" || die "Profil okunamadı: $p — 'aws sso login --profile $p' dene."
    say "$p"
  done
  grep -q aws_access_key_id "$out" || die "Hiçbir AWS profili okunamadı."
  mv "$out" "$LOCAL/aws-creds"
}

write_env() {
  mkdir -p "$LOCAL"; chmod 700 "$LOCAL"
  local out=$LOCAL/portal.env.tmp
  : > "$out"; chmod 600 "$out"

  if kubectl --context "$CTX" -n "$NS" get secret sre-portal-grafana -o json \
       --request-timeout=30s 2>/dev/null \
     | python3 -c '
import base64, json, sys
for k, v in json.load(sys.stdin)["data"].items():
    print(k + "=" + base64.b64decode(v).decode())
' >> "$out" 2>/dev/null && grep -q '^GRAFANA_URL=' "$out"; then
    say "Grafana bilgileri cluster secret'ından alındı"
  else
    say "UYARI: Grafana secret'ı okunamadı (VPN kapalı ya da yetki yok)."
    say "        Genel bakış, SLO ve değişiklikler sayfaları 500 verecek."
    say "        VPN'i açıp tekrar çalıştır, ya da GRAFANA_* değerlerini"
    say "        $LOCAL/portal.env dosyasına elle ekle."
  fi

  # Ortama özel, sır olmayan değerler (PROM_DS_UID, SRE_TEAM, ...).
  [ -f "$REPO/deploy.env" ] && grep -E '^[A-Z_]+=' "$REPO/deploy.env" \
    | grep -v '^ECR_REGISTRY=' >> "$out" || true

  {
    echo "COST_AWS_PROFILE=$COST_PROFILE"
    echo "IDLE_AWS_ACCOUNTS=$ACCOUNTS"
    echo "AWS_REGION=${AWS_REGION:-eu-central-1}"
  } >> "$out"
  mv "$out" "$LOCAL/portal.env"
}

case "${1:-up}" in
  up)
    need_docker
    step "AWS için geçici kimlik üretiliyor (~1 saat geçerli)"; write_creds
    step "Ortam değişkenleri hazırlanıyor";                     write_env
    step "İmajlar derleniyor ve konteynerler kaldırılıyor"
    docker compose up -d --build
    step "Yoklanıyor"
    for _ in $(seq 1 30); do
      [ "$(curl -s -o /dev/null -w '%{http_code}' "http://localhost:$PORT/" || true)" = 200 ] && break
      sleep 2
    done
    say "http://localhost:$PORT"
    say "İlk açılışta veriler ~30 saniyede gelir, sonrası önbellekten."
    say "Kimlikler dolunca: ./scripts/portal-local.sh creds"
    ;;

  creds)
    step "Kimlikler tazeleniyor"; write_creds
    docker compose up -d --force-recreate portal-api
    say "API yeniden kalktı."
    ;;

  agents)
    # port-forward servise değil, o andaki POD'a bağlanır: agent'lara deploy
    # yapıldığında tünel ölür ve /cloudwatch/ ile /eks/ yine 502 verir.
    step "Agent tünelleri açılıyor (9101, 9102)"
    kubectl --context "$CTX" -n "$NS" port-forward svc/cloudwatch-agent 9101:80 &
    kubectl --context "$CTX" -n "$NS" port-forward svc/eks-agent 9102:8080 &
    sleep 5
    CLOUDWATCH_UPSTREAM=host.docker.internal:9101 \
    EKS_UPSTREAM=host.docker.internal:9102 \
      docker compose up -d --force-recreate portal-web
    say "Tüneller bu kabuk açık kaldığı sürece yaşar."
    wait
    ;;

  status)
    docker compose ps 2>/dev/null || say "compose çalışmıyor"
    step "Uçlar"
    for p in health overview slo changes cluster idle query-cost log-cost; do
      printf '  %-12s %s\n' "$p" \
        "$(curl -s -m 120 -o /dev/null -w '%{http_code}' "http://localhost:$PORT/_portal/api/$p" || echo '---')"
    done
    ;;

  down)
    docker compose down
    say "Kapatıldı. Kimlik dosyaları $LOCAL altında duruyor."
    ;;

  *) die "Bilinmeyen komut: $1 (up | creds | agents | status | down)" ;;
esac
