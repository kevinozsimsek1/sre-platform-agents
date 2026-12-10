# SRE Portal

Prod'daki alertleri, olayları, deploy'ları, SLO'ları, maliyeti ve nöbet yükünü tek yerden görmek için yaptığımız portal. Veriyi Grafana'dan ve AWS'den okuyor, hiçbir şeyi değiştirmiyor. Bir alerte tıklayınca nereye bakman gerektiği linkleriyle geliyor, istersen agent'a da araştırtabiliyorsun.

İki parçası var. `web/` klasöründe arayüz duruyor (React). `api/` klasörü arka taraf (Python, FastAPI), Grafana, Prometheus ve AWS'den veriyi o çekiyor. nginx ikisini tek adreste topluyor, agent sohbetlerini de (`/cloudwatch/`, `/eks/`) aynı yerden açıyor.

## Son değişiklikler

| Tarih | Ne değişti |
|---|---|
| Aralık 2026 | "Atıl kaynaklar" sayfasının adı **Kaynak denetimi** oldu. Sarı "atıl" etiketi de "az kullanılıyor" diye değişti, çünkü o etiket kesin hüküm değil, şüphe. |
| Aralık 2026 | Bilgi kutuları açılırken bir an köşede görünüp yerine zıplamıyor, yukarı doğru açılanlar da artık doğru hizalanıyor. |
| Aralık 2026 | CloudWatch agent'ının sol üstünde portala dönüş oku var. Agent her cevabın altında o cevapta kaç token harcadığını gösteriyor, üzerine gelince girdi, çıktı, düşünme ve kaç LLM çağrısı yapıldığı da çıkıyor. |
| Kasım 2026 | Kaynak denetimi taraması geldi. Bütün hesaplarda ve bölgelerde boşta duran makine, disk, NAT ve yük dengeleyiciyi ölçerek buluyor. Tutarlar gerçek faturadan hesaplanıyor, bir şeye "kullanılmıyor" demek için metrik şart. |
| Kasım 2026 | AWS faturası günde bir kez çekiliyor. Geçici bir AWS hatası artık sayfayı saatlerce boş bırakmıyor. |
| Kasım 2026 | Genel bakıştaki rakamlar tıklanabilir oldu, sahipsiz olaylar ve cluster durumu en üste alındı. |
| Kasım 2026 | Maliyet sayfaları geldi: gerçek AWS faturası, sorgu maliyeti, log maliyeti ve kişiye atanabilen tasarruf görevleri. |
| Kasım 2026 | Sinyal haritası sayfası eklendi. Prod'daki telemetrinin nereden gelip nereye gittiğini gösteriyor. |

## Lazım olanlar

Docker, Grafana'ya giriş yapabildiğin bir kullanıcı (kullanıcı adı ve şifre) ya da service account token yeterli. Kodu değiştireceksen Node 22 veya üstü ve Python 3.13 de lazım.

## En kolay yol: Docker ile çalıştırmak

1. Repoyu indir ve klasöre gir.

```bash
git clone https://github.com/kevinozsimsek1/sre-platform-agents.git
cd sre-platform-agents
```

2. İki image'ı build et.

```bash
docker build -t sre-portal .
docker build -t sre-portal-api api
```

3. Çalıştır. Grafana adresini, kullanıcı adını ve şifreni kendi bilgilerinle değiştir, başka bir şey yazmana gerek yok.

```bash
docker network create sre-portal

docker run -d --name portal-api --network sre-portal \
  -e GRAFANA_URL=https://grafana.sirketin.com \
  -e GRAFANA_USER=kullanici_adin \
  -e GRAFANA_PASS=sifren \
  -v sre-portal-data:/data \
  sre-portal-api

docker run -d --name portal-web --network sre-portal -p 8088:80 \
  -e CLOUDWATCH_UPSTREAM=127.0.0.1:9 \
  -e EKS_UPSTREAM=127.0.0.1:9 \
  -e PORTAL_API_UPSTREAM=portal-api:8000 \
  sre-portal
```

4. Tarayıcıda http://localhost:8088 adresini aç. İlk açılışta veri 15 ile 20 saniye arası yüklenir, sonra hızlanır.

Agent'lar lokalde olmadığı için agent kartları "kapalı" görünür, bu normal.

Kapatmak için:

```bash
docker rm -f portal-api portal-web
```

### Lokal portaldan cluster'daki agent'a bağlanmak

CloudWatch agent'ını lokal portalın içinden kullanmak istersen önce agent'a port-forward aç:

```bash
kubectl port-forward -n mcp-llm-agent svc/cloudwatch-agent 9101:80
```

Sonra `portal-web` container'ını şu iki değişiklikle başlat:

```bash
docker run -d --name portal-web --network sre-portal -p 8088:80 \
  --add-host=host.docker.internal:host-gateway \
  -e CLOUDWATCH_UPSTREAM=host.docker.internal:9101 \
  -e EKS_UPSTREAM=127.0.0.1:9 \
  -e PORTAL_API_UPSTREAM=portal-api:8000 \
  sre-portal
```

`--add-host` satırını atlama. Onsuz nginx `host.docker.internal` adresine önce IPv6 ile gitmeye çalışıyor, bağlanamayınca agent'ı ölü sayıyor ve ara ara "Bad Gateway" görüyorsun.

Bir de şunu bil: port-forward servise değil, açıldığı andaki tek bir pod'a bağlanır. Agent yeniden deploy edilince eski pod kapanır ve bağlantı kopar. Deploy'dan sonra port-forward'ı kapatıp tekrar aç.

## Kodu değiştireceksen

Burada her şey kaydettiğin anda yenileniyor, tekrar build almana gerek yok.

API'yi başlat:

```bash
cd api
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
GRAFANA_URL=https://grafana.sirketin.com GRAFANA_USER=kullanici_adin GRAFANA_PASS=sifren DATA_DIR=./data \
.venv/bin/uvicorn app.main:app --reload --port 8000
```

Başka bir terminalde arayüzü başlat:

```bash
cd web
npm ci
npm run dev
```

Sonra http://localhost:5173/_portal/ adresini aç.

## Veriyi Grafana'dan nasıl alıyor

Portal Grafana'ya kendi kullanıcısıyla bağlanıyor. `GRAFANA_TOKEN` verirsen token ile, vermezsen `GRAFANA_USER` ve `GRAFANA_PASS` ile giriyor. Grafana ile konuşan kod `api/app/grafana.py` dosyasında ve bilerek sadece GET isteği atıyor. Yani portal Grafana'da hiçbir alerti, dashboard'u ya da ayarı değiştiremez. Grafana'yı yormamak için aynı anda en fazla 6 istek gidiyor.

Neyi nereden okuduğu:

| Ne | Grafana'da nereden |
|---|---|
| Alert kuralları | `/api/v1/provisioning/alert-rules` |
| Kuralların şu anki durumu (firing, pending) | `/api/prometheus/grafana/api/v1/rules` |
| Bildirim kanalları ve yönlendirme | `/api/v1/provisioning/contact-points` ve `/api/v1/provisioning/policies` |
| Klasörler ve dashboard'lar | `/api/folders`, `/api/search`, `/api/dashboards/uid/...` |
| Deploy ve olay işaretleri | `/api/annotations` |
| SLO ve cluster metrikleri | Grafana'nın Prometheus proxy'si, `/api/datasources/proxy/uid/<uid>/api/v1/query` |
| Log grupları | CloudWatch datasource'u, `/api/datasources/uid/<uid>/resources/log-groups` |

Prometheus'a doğrudan değil Grafana'nın üzerinden gidiyoruz. Böylece portalın Prometheus'a ayrıca erişim izni olması gerekmiyor, Grafana'da ne görebiliyorsa portal da onu görüyor. Datasource UID'ini vermezsen adında "prod" geçen Prometheus'u kendisi buluyor.

Gelen veri bellekte önbelleğe alınıyor. Geçmiş günler ve kural tanımları pek değişmediği için uzun süre saklanıyor, Grafana'ya giden trafik bu yüzden az. Bir istek hata verirse elde eski veri varsa o gösteriliyor, yoksa hata sadece 60 saniye tutulup tekrar deneniyor.

Fatura, kaynak denetimi ve CloudWatch metrikleri Grafana'dan gelmiyor. Onları API doğrudan AWS'den okuyor (boto3). Lokalde senin AWS profilinle, cluster'da pod'a verilen rolle.

## Ayarlar

API'nin okuduğu ortam değişkenleri:

| Değişken | Ne işe yarıyor |
|---|---|
| `GRAFANA_URL` | Grafana adresi |
| `GRAFANA_USER` / `GRAFANA_PASS` | Grafana kullanıcısı. Token varsa onun yerine `GRAFANA_TOKEN` kullan |
| `GRAFANA_ORGS` | Alert kurallarının olduğu org'lar, varsayılan `3,1` |
| `PROM_DS_UID` | SLO hesabı için Prometheus datasource UID'i. Boş bırakırsan portal Grafana'dan kendisi bulur (adında "prod" geçeni seçer) |
| `TEMPO_DS_UID` | Trace linkleri için Tempo datasource UID'i. Boş bırakırsan kendisi bulur |
| `PROD_DS_PATTERN` | Portal sadece prod'u gösterir. Kuralın baktığı veri kaynaklarının hepsinin adında bu geçmeli, varsayılan `prod`. Boş bırakırsan filtre kapanır |
| `NONPROD_TITLE_PATTERN` | Adında dev, qa, uat, test, staging ya da bm geçen kurallar alınmaz. Değiştirmek istersen regex yaz |
| `SRE_TEAM` | Olayların atanabileceği kişiler, virgülle: `Ali,Ayşe,Mehmet`. Boş bırakırsan atama kapalı olur |
| `LOG_GROUP_PREFIX` | Servis loglarının CloudWatch'taki yeri. Bu önekle başlayıp servis adıyla biten log grubu bulunur, varsayılan `/aws/containerinsights/` |
| `AWS_PROD_ACCOUNT` | AWS linklerinin yanında gösterilen hesap numarası (zorunlu değil) |
| `COST_AWS_PROFILE` | Fatura ve kaynak denetimi için AWS profili. Cluster'da boş kalır, orada pod'un rolü kullanılır |
| `IDLE_AWS_ACCOUNTS` | Kaynak denetiminin tarayacağı hesaplar, `etiket=profil` çiftleri halinde. Boşsa sadece `COST_AWS_PROFILE` taranır |
| `ADMIN_PASSWORD_HASH` | Denetim kaydı ekranının şifresi (aşağıya bak) |
| `DATA_DIR` | Agent analizlerinin ve denetim kaydının yazıldığı klasör |
| `AGENTS_JSON` | Agent listesi. Yeni bir agent eklemek için buraya eklemen yeterli |

Maliyet sayfaları için API'nin AWS'ye okuma yetkisiyle bağlanabilmesi lazım. Lokalde AWS profilini vermek için API container'ına şunları ekle:

```bash
-e AWS_PROFILE=profil_adin -e HOME=/home/portal -v $HOME/.aws:/home/portal/.aws:ro
```

## Servis hedefleri (SLO)

Hedefler portalın Yönetim ekranından (Servis hedefleri sekmesi) belirlenir. Orada her servis için mevcut hedef, gerçekleşen değer ve portalın verdiği öneri yan yana durur. Öneri herkese açık sayfada görünmez.

Kaydedilen hedefler cluster'da `sre-portal-slo-targets` ConfigMap'inde saklanır, lokalde `DATA_DIR/slo-targets.json` dosyasında. Pod'un yetkisi sadece bu ConfigMap'i okuyup güncellemek. Her değişiklik denetim kaydına düşer.

`api/slo-targets.toml` sadece başlangıç değerleri için. Ekrandan girilen hedefler onun üstüne yazılır.

## Denetim kaydı şifresi

Denetim kaydı ekranı sadece admin içindir. Kullanıcı adı `root`. Şifreyi düz yazmıyoruz, hash'ini veriyoruz. Hash'i şöyle üretirsin:

```bash
cd api
read -s "PW?Şifre: " && echo
ADMIN_PW="$PW" .venv/bin/python -c "import os;from app.audit import make_hash;print(make_hash(os.environ['ADMIN_PW']))"
unset PW
```

Çıkan değeri `ADMIN_PASSWORD_HASH` olarak ver. Bash kullanıyorsan ilk satırı `read -s -p "Şifre: " PW && echo` diye yaz.

## Kubernetes'te ne yapıyoruz

Portal ve agent'lar LLM cluster'ında, `mcp-llm-agent` namespace'inde duruyor. Bu namespace'te üç deployment var:

| Deployment | İçinde ne var |
|---|---|
| `agent-gateway` | Aynı pod'da iki container. `gateway` nginx ve portal arayüzü, `portal-api` arka taraf |
| `cloudwatch-agent` | CloudWatch agent'ı (MCP araçları ve sohbet arayüzü) |
| `eks-agent` | EKS agent'ı |

Agent'ların arkasındaki model (vLLM) ayrı bir namespace'te, GPU node'unda çalışıyor.

İstek önce `agent-gateway`'deki nginx'e geliyor. `/` portalın kendisi, `/_portal/api/` aynı pod'daki `portal-api`, `/cloudwatch/` ve `/eks/` ise ilgili agent. Agent arayüzleri `/chat` gibi kök yollar kullandığı için nginx bir isteğin hangi agent'a ait olduğunu önce Referer'dan, o yoksa son seçilen agent'ı tutan `agent` çerezinden anlıyor. Ayarı `templates/default.conf.template` dosyasında.

`portal-api`'nin cluster'daki yetkisi bilerek dar tutuldu. `sre-portal` ServiceAccount'u sadece iki ConfigMap'i okuyup güncelleyebiliyor, biri servis hedefleri (`sre-portal-slo-targets`), diğeri olay atamaları (`sre-portal-state`). Cluster'daki başka hiçbir şeyi göremiyor. Grafana bilgileri `sre-portal-grafana` Secret'ından, admin şifresinin hash'i `sre-portal-admin` Secret'ından geliyor. Agent analizleri ve denetim kaydı pod'un geçici diskinde (emptyDir) tutuluyor.

Portala şimdilik dışarıdan bir adres yok, `kubectl port-forward` ile giriliyor.

### Cluster'a deploy

Önce proje klasöründe (README'nin olduğu yerde) `deploy.env` dosyasını oluştur ve içini doldur. Bu dosya git'e gitmez.

```bash
cp deploy.env.example deploy.env
```

Image'ları amd64 için build edip ECR'a gönder:

```bash
set -o pipefail
set -a; source deploy.env; set +a
aws ecr get-login-password --region eu-central-1 | docker login --username AWS --password-stdin $ECR_REGISTRY
docker buildx build --platform linux/amd64 -t $ECR_REGISTRY/agent-gateway:latest --push .
docker buildx build --platform linux/amd64 -t $ECR_REGISTRY/agent-gateway:api --push api
```

API image'ı ayrı bir repoya değil, `agent-gateway` reposuna `api` etiketiyle gider (ayrı repo açma yetkimiz yok).

Secret'lar cluster'da olmalı: `sre-portal-grafana` (GRAFANA_URL, GRAFANA_USER, GRAFANA_PASS) ve `sre-portal-admin` (ADMIN_USER, ADMIN_PASSWORD_HASH).

Sonra manifesti uygula:

```bash
envsubst '$ECR_REGISTRY $PROM_DS_UID $TEMPO_DS_UID $AWS_PROD_ACCOUNT $SRE_TEAM' < k8s.yaml | kubectl apply -f -
kubectl rollout restart deploy/agent-gateway -n mcp-llm-agent
```

Portala girmek için:

```bash
kubectl port-forward -n mcp-llm-agent svc/agent-gateway 8080:80
```

ve http://localhost:8080 adresini aç.

## Bunu nasıl daha doğru yaparız

Şu anki kurulum çalışıyor ama bir ekibin her gün kullanacağı bir şey için birkaç eksiği var. Önem sırasıyla:

1. **Portalı GPU node'undan ayıralım.** Cluster'da şu an tek node var, o da GPU node'u. Gece kapanınca portal da, agent'lar da kapanıyor. Oysa GPU'ya sadece vLLM ihtiyaç duyuyor. Küçük bir CPU node grubu açıp portal ile agent pod'larını oraya koyarsak GPU kapalıyken de portal açık kalır, sadece "Agent ile araştır" o saatlerde çalışmaz.

2. **`latest` yerine sabit etiket kullanalım.** Şu an image'ı hep `latest` etiketiyle gönderip `rollout restart` yapıyoruz. Bu durumda cluster'da hangi kodun çalıştığı belli olmuyor, bir şey bozulunca geri dönmek de zor. CloudWatch agent'ında yaptığımız gibi tarih ve commit içeren bir etiket (`llm-first-20261209-b182c8f` gibi) kullanırsak manifest değiştiği an rollout kendiliğinden başlar, geri almak da tek komut olur: `kubectl rollout undo`.

3. **Grafana'ya kişisel kullanıcıyla değil service account ile bağlanalım.** Grafana'da Viewer rolünde bir service account açıp token'ını `GRAFANA_TOKEN` olarak verirsek portal bir kişinin şifresine bağlı kalmaz. O kişinin şifresi değişince ya da hesabı kapanınca portal durmaz. Sadece okuyabildiği de Grafana tarafında garanti altına girer, bugün bunu sadece bizim kodumuz sağlıyor.

4. **AWS yetkisini IRSA ile verelim.** `sre-portal` ServiceAccount'una şu an bir IAM rolü bağlı değil. Maliyet ve kaynak denetimi sayfalarının cluster'da düzgün çalışması için sadece okuma yetkisi olan bir rol bağlamak lazım (`ce:GetCostAndUsage` ve describe çağrıları). CloudWatch agent'ında bu zaten böyle.

5. **Denetim kaydını kalıcı diske alalım.** Denetim kaydı ve agent analizleri emptyDir'da duruyor, pod her yeniden başladığında siliniyor. Denetim kaydının kaybolması işin amacına ters. Küçük bir PVC (1 GiB gp3 yeter) bunu çözer.

6. **Port-forward yerine şirket içinden bir adres verelim.** Bugün portala girmek için herkesin kubectl yetkisi olması gerekiyor, port-forward da deploy sonrası kopuyor. Sadece şirket ağından erişilen bir ALB Ingress ve önüne SSO girişi koyarsak herkes tarayıcıdan girer. Denetim kaydı da o zaman kimin ne yaptığını gerçek kullanıcı adıyla yazar.

7. **Secret'ları elle oluşturmayalım.** Şu an `sre-portal-grafana` ve `sre-portal-admin` elle `kubectl create secret` ile kuruluyor, cluster yeniden kurulursa unutulur. AWS Secrets Manager'da tutup External Secrets ile cluster'a çekmek daha sağlam olur.

## Bilmen gerekenler

Bu repo herkese açık. İçinde şifre ya da token yok, hepsi ortam değişkeninden veya cluster'daki Secret'lardan geliyor. `deploy.env` git'e girmiyor, öyle kalsın.

Portal Grafana'ya sadece okuma isteği atıyor, hiçbir alerti ya da dashboard'u değiştiremez.

Agent analizleri ve denetim kaydı pod'un geçici diskinde duruyor. Pod yeniden başlarsa silinir.

Agent'lar GPU node açıkken çalışıyor. Lokalde GPU kapalıyken sadece "Agent ile araştır" hata verir, gerisi çalışır. Cluster'da ise portal da aynı node üzerinde olduğu için GPU kapalıyken portal da kapalıdır.
