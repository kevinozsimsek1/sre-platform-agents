"""Maliyet bulgularını atanabilir görevlere çevirir.

Her görev şunu söyler: ne yapılacak, neden, kaç dolar kazandırır, nerede.
Görev kimliği bulgudan türediği için sabittir: analiz yenilenince atama kaybolmaz.
Atama ve "tamamlandı" durumu, olay atamalarıyla aynı kalıcı kayıtta tutulur.
"""
from __future__ import annotations

import time
from typing import Any

from . import config, store

DOC = "cost-tasks"
KEEP_DAYS = 180
TARGET_REFRESH_S = 60       # hızlı yenilenen dashboard'lar için önerilen süre
MIN_USD = 0.25              # bu tutarın altında kalan iyileştirme için görev açılmaz


MIN_PER_MONTH = 30 * 24 * 60.0   # log hacmi 30 günlük pencereden geliyor


def _scan_weight(r: dict) -> float:
    """Logs Insights kuralının tarama hacmine katkısı: pencere × log grubu × aylık tarama.

    Yalnız kurallar arası sıralama için; dolar hesabında KULLANILMAZ (bkz. _scan_gb).
    """
    return sum(l["window_min"] * max(len(l["groups"]), 1) for l in r["logs"]) * r["evals_month"]


def _scan_gb(r: dict, log_gb: dict[str, float] | None) -> tuple[float, int]:
    """Kuralın ayda gerçekten taradığı GB ve hacmi bilinmeyen log grubu sayısı.

    Bir tarama, penceresi kadarlık veriyi okur: grubun aylık hacmi × (pencere ÷ ay).
    Bunu ``evals_month`` kez yapar. Grubun hacmini bilmiyorsak sayarız ve
    söyleriz; tahmin etmeyiz.
    """
    if not log_gb:
        return 0.0, sum(len(l["groups"]) for l in r["logs"])
    gb = 0.0
    unknown = 0
    for l in r["logs"]:
        for g in l["groups"]:
            v = log_gb.get(g)
            if v is None:
                unknown += 1
            else:
                gb += v * (l["window_min"] / MIN_PER_MONTH) * r["evals_month"]
    return gb, unknown


def logs_coverage(cost: dict[str, Any], log_gb: dict[str, float] | None) -> dict[str, Any]:
    """Grafana alert kuralları, Logs Insights faturasının ne kadarını açıklıyor?

    Bu oran yazılmazsa, fatura ile görevlerin toplamı arasındaki fark okuyanı
    yanıltır: "kalemi kurallara bölelim" hatası tam buradan doğmuştu.
    """
    bill = cost.get("bill") or {}
    sc = (bill.get("scanned") or {}) if bill.get("available") else {}
    billed_gb = float(sc.get("quantity") or 0)
    rules = cost.get("log_rules") or []
    if not log_gb or not billed_gb:
        return {"measured": False, "rules": len(rules), "billed_gb": billed_gb or None}
    gb = 0.0
    unknown = 0
    for r in rules:
        g, u = _scan_gb(r, log_gb)
        gb += g
        unknown += u
    return {
        "measured": True, "rules": len(rules), "rule_gb": round(gb, 1),
        "billed_gb": round(billed_gb, 1), "share": round(gb / billed_gb, 3),
        "billed_usd": round(float(sc.get("cost") or 0), 2),
        "rule_usd": round(gb * (float(sc.get("cost") or 0) / billed_gb), 2),
        "unknown_groups": unknown,
    }


def build(cost: dict[str, Any], log_gb: dict[str, float] | None = None) -> list[dict[str, Any]]:
    """Sorgu maliyeti analizinden görev listesi üretir (saf fonksiyon).

    ``log_gb``: log grubu -> aylık alım GB. Logs Insights tutarları buradan ölçülür.
    Verilmezse tutar iddia edilmez, görev "tutar ölçülemedi" diye çıkar.

    Tutar neden paylaştırmayla değil ölçümle bulunuyor: Logs Insights fatura kalemi
    hesaptaki BÜTÜN taramayı içerir — konsoldan elle çalıştırılan sorgular, dashboard
    panelleri, diğer araçlar. Kalemi yalnız Grafana alert kurallarına bölmek, o
    kuralların taramanın %100'ü olduğunu varsaymak demekti; ölçüm bunun ~%15 olduğunu
    gösterdi, yani tutarlar ~7 kat şişiyordu. Artık birim fiyat faturadan
    (tutar ÷ taranan GB), miktar ölçümden geliyor.
    """
    tasks: list[dict[str, Any]] = []
    bill = cost.get("bill") or {}
    sc = (bill.get("scanned") or {}) if bill.get("available") else {}
    scanned_cost = float(sc.get("cost") or 0)
    scanned_qty = float(sc.get("quantity") or 0)
    usd_per_gb = (scanned_cost / scanned_qty) if scanned_qty else 0.0
    log_rules = cost.get("log_rules") or []
    total_scan = sum(_scan_weight(r) for r in log_rules) or 1.0

    # 1) Logs Insights: pencere, değerlendirme aralığından uzun → aynı loglar yeniden taranıyor
    for r in log_rules:
        worst = max((l["overlap"] or 0 for l in r["logs"]), default=0)
        if worst < 3:
            continue
        win = max(l["window_min"] for l in r["logs"])
        groups = max(len(l["groups"]) for l in r["logs"])
        every_min = r["every_s"] // 60 or 1
        gb, unknown = _scan_gb(r, log_gb)
        measured = bool(log_gb) and unknown == 0 and usd_per_gb > 0
        now_usd = round(gb * usd_per_gb, 2) if measured else None
        saving = round(now_usd * (1 - 1 / worst), 2) if measured and worst else None
        math = [
            f"taranan hacim = Σ(log grubu aylık GB × pencere ÷ ay) × aylık tarama = {gb:,.1f} GB/ay".replace(",", "."),
            f"birim fiyat = faturadaki Logs Insights tutarı ÷ taranan GB = ${scanned_cost:,.2f} ÷ {scanned_qty:,.0f} GB = ${usd_per_gb:.5f}/GB".replace(",", "."),
            f"şu anki tutar = {gb:,.1f} GB × ${usd_per_gb:.5f} = ${now_usd:,.2f}".replace(",", "."),
            f"kazanç = tutar × (1 − 1 ÷ israf) = ${now_usd:,.2f} × (1 − 1 ÷ {worst:g}) = ${saving:,.2f}".replace(",", ""),
        ] if measured else [
            "tutar ölçülemedi: " + ("log grubu hacimleri bilinmiyor (Log maliyeti sayfası henüz çalışmadı)"
                                    if not log_gb else f"{unknown} log grubunun hacmi bilinmiyor"),
            "Birim fiyat faturadan gelir ama miktar ölçülemeden tutar yazılmaz.",
        ]
        tasks.append({
            "id": f"logs-window:{r['org']}:{r['uid']}",
            "kind": "logs_window", "severity": "crit" if worst >= 10 else "warn",
            "title": f"«{r['title'].strip()}» kuralında aynı loglar {worst:g} kez yeniden taranıyor",
            "fix": f"Değerlendirme aralığını {every_min} dakikadan {win:g} dakikaya çıkarın: sorgu aynı veriyi görür, "
                   f"yalnız daha seyrek bakar; tarama {worst:g} kat azalır, karşılığında alarm en geç {win:g} dakika "
                   f"gecikir. Alternatif, pencereyi {win:g} → {every_min} dakikaya indirmek; bu alarmı hızlı tutar ama "
                   f"ÖNCE sorguyu okuyun: sorgu {win:g} dakikalık bir aralıkta gruplayıp sayıyorsa "
                   f"(bin/stats), pencereyi kısaltmak gerçek bir hatayı kaçırabilir.",
            "why": f"Kural her {r['every_s']} saniyede {win:g} dakikalık veriyi {groups} log grubunda yeniden tarıyor; "
                   f"ayda {r['evals_month']:,} tarama yapıyor.".replace(",", "."),
            "saving_usd": saving, "current_usd": now_usd, "measured": measured,
            "saving_note": f"tarama hacmi {worst:g} kat azalır",
            "math": math,
            "where": f"Grafana · alert kuralı · {r['group']}",
            "links": [{"label": "Kuralı aç", "url": f"{config.GRAFANA_URL}/alerting/grafana/{r['uid']}/view?orgId={r['org']}"}],
        })

    # 2) GERÇEKTEN aynı Logs sorgusunu çalıştıran kural çiftleri
    #
    # Eskiden anahtar yalnız (org, log grupları, pencere) idi: sorgu metnine hiç bakılmıyordu.
    # Bu yüzden aynı gruplara aynı pencerede bakan ama FARKLI şey ölçen iki kural
    # ("giriş hataları" ile "genel başarı oranı" gibi) "birebir kopya" ilan ediliyordu.
    # Artık sorgu metni de anahtara dahil; metin farklıysa kopya denmez.
    def _qtext(r: dict) -> tuple:
        """Kuralın Logs Insights sorgu metinleri, boşluk/büyük-küçük farkı normalize edilmiş.

        Metin ``logs`` girdilerinde değil ``queries`` altında duruyor.
        """
        return tuple(sorted(
            " ".join((q.get("text") or "").split()).lower()
            for q in (r.get("queries") or []) if q.get("kind") == "logs" and (q.get("text") or "").strip()
        ))

    pairs: dict[tuple, list[dict]] = {}
    for r in log_rules:
        groups = tuple(sorted(g for l in r["logs"] for g in l["groups"]))
        if not groups:
            continue
        pairs.setdefault((r["org"], groups, tuple(l["window_min"] for l in r["logs"]), _qtext(r)), []).append(r)
    for key, rs in pairs.items():
        if len(rs) < 2 or not any(t for t in key[3]):
            continue                      # sorgu metni okunamadıysa kopya iddia etme
        extra_gb = sum(_scan_gb(r, log_gb)[0] for r in rs[1:])
        unknown = sum(_scan_gb(r, log_gb)[1] for r in rs[1:])
        measured = bool(log_gb) and unknown == 0 and usd_per_gb > 0
        saving = round(extra_gb * usd_per_gb, 2) if measured else None
        tasks.append({
            "id": f"logs-dup:{key[0]}:{'|'.join(sorted(r['uid'] for r in rs))}",
            "kind": "logs_duplicate", "severity": "warn",
            "title": f"{len(rs)} kural birebir aynı log sorgusunu çalıştırıyor",
            "fix": "Tek kurala indirin ve seviyeleri eşikle ayırın (ör. aynı sorgu üzerinde Warning ve Critical için "
                   "farklı eşik). Böylece tarama bir kez yapılır.",
            "why": "Aynı pencere, aynı log grupları ve aynı sorgu metni. Karşılaştırmak için ikisini de açıp "
                   "hangisinin kalacağına karar verin: "
                   + ", ".join(f"«{r['title'].strip()}» (her {r['every_s']} sn)" for r in rs),
            "saving_usd": saving, "current_usd": saving, "measured": measured,
            "saving_note": f"tarama {len(rs)} kattan 1 kata iner",
            "math": [
                f"fazladan taranan hacim = {len(rs) - 1} kopya kuralın taraması = {extra_gb:,.1f} GB/ay".replace(",", "."),
                f"birim fiyat = ${scanned_cost:,.2f} ÷ {scanned_qty:,.0f} GB = ${usd_per_gb:.5f}/GB".replace(",", "."),
                f"kazanç = {extra_gb:,.1f} GB × ${usd_per_gb:.5f} = ${saving:,.2f}".replace(",", "."),
            ] if measured else ["tutar ölçülemedi: log grubu hacimleri bilinmiyor."],
            "where": "Grafana · alert kuralları",
            "links": [{"label": r["title"].strip()[:38] or "Kural", "url": f"{config.GRAFANA_URL}/alerting/grafana/{r['uid']}/view?orgId={r['org']}"} for r in rs],
        })

    # 3) Hızlı yenilenen, CloudWatch sorgusu olan dashboard'lar
    for d in cost.get("dashboards") or []:
        cur = d.get("real_cost_month")
        if not d["every_s"] or d["every_s"] >= TARGET_REFRESH_S or not cur:
            continue
        saving = round(cur * (1 - d["every_s"] / TARGET_REFRESH_S), 2)
        if saving < MIN_USD:
            continue
        tasks.append({
            "id": f"dash-refresh:{d['org']}:{d['uid']}",
            "kind": "dashboard_refresh", "severity": "warn",
            "title": f"«{d['title']}» {d['refresh']} yenileniyor",
            "fix": f"Yenileme süresini {d['refresh']} → 1 dakika yapın ve dashboard'ı bu ayarla kaydedin "
                   "(kaydedilen ayar, dashboard'ı açan herkes için varsayılan olur).",
            "why": f"{d['cloudwatch_metric']} CloudWatch metrik sorgusu {d['every_s']} saniyede bir tekrar gidiyor. "
                   f"1 dakikaya çıkmak sorgu sayısını {TARGET_REFRESH_S // d['every_s']} kat azaltır.",
            "saving_usd": saving, "current_usd": round(cur, 2),
            "saving_note": f"sorgu {TARGET_REFRESH_S // d['every_s']} kat azalır",
            "math": [
                f"ölçülen yük = panellerin istediği metrik × (30 gün ÷ yenileme) = {d.get('metrics_per_refresh') or d['cloudwatch_metric']} × ({30 * 86400:,} sn ÷ {d['every_s']} sn) = {d.get('load_month', 0):,} metrik/ay".replace(",", "."),
                f"pay = metrik sorgusu fatura kalemi × (bu dashboard'ın yükü ÷ toplam yük) = ${cur:,.2f}",
                f"kazanç = pay × (1 − mevcut yenileme ÷ hedef yenileme)",
                f"       = ${cur:,.2f} × (1 − {d['every_s']} sn ÷ {TARGET_REFRESH_S} sn) = ${saving:,.2f}",
            ],
            "where": f"Grafana · dashboard{' · ' + d['folder'] if d['folder'] else ''}",
            "links": [{"label": "Yenileme ayarını aç", "url": d.get("settings_url") or d["url"]}],
        })

    # 4) Aynı adı taşıyan kopya dashboard'lar
    by_title: dict[str, list[dict]] = {}
    for d in cost.get("dashboards") or []:
        if d["cloudwatch_metric"] or d["cloudwatch_logs"]:
            by_title.setdefault(d["title"], []).append(d)
    for title, ds in by_title.items():
        if len(ds) < 2:
            continue
        ds = sorted(ds, key=lambda x: -(x.get("real_cost_month") or 0))
        saving = round(sum(x.get("real_cost_month") or 0 for x in ds[1:]), 2)
        tasks.append({
            "id": f"dash-dup:{title}",
            "kind": "dashboard_duplicate", "severity": "warn" if saving >= MIN_USD else "info",
            "title": f"«{title}» adında {len(ds)} dashboard var",
            "fix": "Hangisinin güncel olduğuna karar verip diğerlerini silin. Silmek istenmiyorsa en az "
                   "yenilemelerini kapatın; kapalı yenileme sorgu atmaz.",
            "why": "Hepsini açıp karşılaştırın; genelde en güncel olan kalır. Kopyalar: "
                   + ", ".join(
                       f"org {x['org']}{'/' + x['folder'] if x['folder'] else ''} — yenileme {x['refresh'] or 'kapalı'}"
                       + (f", ${x['real_cost_month']:.2f}/ay" if x.get("real_cost_month") else "")
                       for x in ds),
            "saving_usd": saving, "current_usd": round(sum(x.get("real_cost_month") or 0 for x in ds), 2),
            "saving_note": "kopya kadar sorgu ortadan kalkar",
            "math": [
                "şu an = kopyaların paylarının toplamı",
                "      = " + " + ".join(f"${x.get('real_cost_month') or 0:,.2f}" for x in ds)
                + f" = ${sum(x.get('real_cost_month') or 0 for x in ds):,.2f}",
                f"kazanç = şu an − en pahalı kopyanın payı (o kalacak)",
                f"       = ${sum(x.get('real_cost_month') or 0 for x in ds):,.2f} − ${ds[0].get('real_cost_month') or 0:,.2f} = ${saving:,.2f}",
            ],
            "where": "Grafana · dashboard",
            "links": [{"label": f"org {x['org']}{' / ' + x['folder'] if x['folder'] else ''}",
                       "url": x.get("settings_url") or x["url"]} for x in ds],
        })

    # 5) Boyutu olmayan / joker içeren sorgular: beklenenden çok metrik çekiyor.
    # Çok sayıda panelde görülebilen bir desen olduğu için yalnızca en pahalı birkaçı için görev açılır.
    widget_tasks: list[dict[str, Any]] = []
    for d in cost.get("dashboards") or []:
        for i, w in enumerate(d.get("widgets") or []):
            if not w["expands"] or (w.get("real_cost_month") or 0) < MIN_USD:
                continue
            q = next((x for x in w["queries"] if x["expands"]), None)
            widget_tasks.append({
                "id": f"widget-dims:{d['org']}:{d['uid']}:{i}",
                "kind": "widget_dimensions", "severity": "info",
                "title": f"«{d['title']}» → «{w['title']}» sorgusu birden çok metriğe açılıyor",
                "fix": "Sorguda boyut (dimension) tanımlayın ve matchExact'i açın; joker yerine ilgilenilen kaynağı seçin. "
                       "Kaynak bazında ayrı panel, tek panelde joker kullanmaktan hem ucuz hem okunur.",
                "why": (f"Sorgu: {q['text']}" if q else "") + f" · bu widget'ta {w['expands']} sorgu çoğalıyor.",
                "saving_usd": None, "current_usd": round(w.get("real_cost_month") or 0, 2),
                "saving_note": "çekilen metrik sayısı öngörülebilir hale gelir",
                "math": [
                    f"panel payı = dashboard'ın payı × (panelin metriği ÷ dashboard'ın metriği)",
                    f"          = ${d.get('real_cost_month') or 0:,.2f} × ({w.get('metrics_per_refresh') or w['metric_queries']} ÷ {d.get('metrics_per_refresh') or d['cloudwatch_metric']}) = ${w.get('real_cost_month') or 0:,.2f}",
                    f"bu panelde {w['expands']} sorgu joker/boyutsuz olduğu için ölçülen metrik sayısı sorgu sayısından fazla",
                ],
                "where": f"Grafana · dashboard{' · ' + d['folder'] if d['folder'] else ''} · panel «{w['title']}»",
                "links": [{"label": "Sorguyu panelde aç",
                           "url": f"{d['url']}&editPanel={w['panel_id']}" if w.get("panel_id") is not None else d["url"]}],
            })
    widget_tasks.sort(key=lambda t: -(t["current_usd"] or 0))
    tasks += widget_tasks[:8]

    # 6) Log alımı: faturanın büyük kalemi ve artıyorsa
    if bill.get("available"):
        months = [m for m in bill.get("months", []) if not m["partial"]]
        ing = float((bill.get("ingest") or {}).get("cost") or 0)
        if ing >= 10 and len(months) >= 2:
            def ingest_of(m: dict) -> float:
                return sum(i["cost"] for i in m["items"] if "DataProcessing-Bytes" in i["usage_type"])
            first, last = ingest_of(months[0]), ingest_of(months[-1])
            if last > first * 1.3:
                tasks.append({
                    "id": "logs-ingest-growth",
                    "kind": "log_ingest", "severity": "warn",
                    "title": f"Log alımı {months[0]['start'][:7]} → {months[-1]['start'][:7]} arasında ${first:.0f}'dan ${last:.0f}'a çıktı",
                    "fix": "Üç yere bakılmalı: uygulamaların log seviyesi (debug/info prod'da gerekli mi), "
                           "log gruplarının saklama süresi (tanımsız olanlar sınırsız tutuluyor) ve "
                           "AWS servislerinin kendi log teslimleri (ALB, WAF, VPC) gerçekten kullanılıyor mu.",
                    "why": f"Faturanın en büyük tek kalemi: {bill['last_full']['start'][:7]} ayında ${ing:.2f}. "
                           "Sorgu maliyetinden değil, üretilen log hacminden geliyor.",
                    "saving_usd": None, "current_usd": round(ing, 2),
                    "saving_note": "saklama ve seviye ayarıyla doğrudan düşer",
                    "math": [
                        "bu rakam pay değil, faturanın kendisi:",
                        f"DataProcessing-Bytes ({bill['last_full']['start'][:7]}) = ${ing:,.2f}",
                        f"birim fiyat = tutar ÷ GB = ${ing:,.2f} ÷ {(bill.get('ingest') or {}).get('quantity', 0):,.1f} GB"
                        + f" = ${(ing / (bill.get('ingest') or {}).get('quantity', 1)):,.4f}/GB" if (bill.get("ingest") or {}).get("quantity") else "",
                    ],
                    "where": "CloudWatch Logs · log grupları",
                    "links": [{"label": "Log gruplarını aç",
                               "url": f"https://{config.AWS_REGION}.console.aws.amazon.com/cloudwatch/home?region={config.AWS_REGION}#logsV2:log-groups"}],
                })

    tasks.sort(key=lambda t: (-(t["saving_usd"] or 0), -(t["current_usd"] or 0)))
    return tasks


async def state() -> dict[str, dict]:
    return await store.get(DOC)


async def assign(tid: str, name: str | None, task: dict) -> dict | None:
    if name is not None and name not in config.SRE_TEAM:
        raise ValueError("Bu isim ekip listesinde yok")
    now = int(time.time() * 1000)

    def fn(d: dict) -> None:
        if name is None:
            d.pop(tid, None)
        else:
            d[tid] = {"to": name, "at": now, "done_at": None, "title": task.get("title", tid),
                      "saving_usd": task.get("saving_usd"), "kind": task.get("kind")}
        cut = now - KEEP_DAYS * 86_400_000
        for k in [k for k, v in d.items() if v.get("at", 0) < cut]:
            d.pop(k)

    return (await store.update(DOC, fn)).get(tid)


async def set_done(tid: str, done: bool) -> dict:
    now = int(time.time() * 1000)

    def fn(d: dict) -> None:
        if tid not in d:
            raise KeyError(tid)
        d[tid]["done_at"] = now if done else None

    return (await store.update(DOC, fn))[tid]


def merge(tasks: list[dict], st: dict[str, dict]) -> list[dict]:
    """Görevlere atama durumunu ekler."""
    return [{**t, "assignee": st.get(t["id"])} for t in tasks]


def history(st: dict[str, dict], tasks: list[dict] | None = None) -> dict[str, Any]:
    """Tamamlanan görevler ve kazandırdıkları.

    Kayıt, görevin kendisinden değil atama kaydından okunur: bir sorun düzeltildiğinde bulgu
    kaybolur ve görev artık üretilmez. "Kazanç" o anda ölçülmüş aylık tutardır; düzeltme
    yerinde kaldığı sürece her ay tekrar eder.
    """
    now = time.time() * 1000
    live = {t["id"] for t in (tasks or [])}
    done = []
    for tid, a in st.items():
        if not a.get("done_at"):
            continue
        months = max((now - a["done_at"]) / (30 * 86_400_000), 0.0)
        done.append({
            "id": tid, "title": a.get("title") or tid, "kind": a.get("kind"),
            "to": a.get("to"), "done_at": a["done_at"],
            "saving_usd": a.get("saving_usd"),
            "months_since": round(months, 2),
            "accrued_usd": round((a.get("saving_usd") or 0) * months, 2),
            # Bulgu artık üretilmiyorsa düzeltme yerinde duruyor demektir
            "still_fixed": tid not in live,
        })
    done.sort(key=lambda x: -x["done_at"])
    monthly = round(sum(x["saving_usd"] or 0 for x in done), 2)
    return {
        "done": done,
        "count": len(done),
        "monthly_usd": monthly,
        "accrued_usd": round(sum(x["accrued_usd"] for x in done), 2),
        "regressed": [x for x in done if not x["still_fixed"]],
        "first_done_at": min((x["done_at"] for x in done), default=None),
        "open_potential_usd": round(sum(t["saving_usd"] or 0 for t in (tasks or []) if not st.get(t["id"], {}).get("done_at")), 2),
    }
