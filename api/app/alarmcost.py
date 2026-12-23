"""CloudWatch alarmlarının maliyeti: hangi alarm ne kadar tutuyor, karşılığı var mı.

Faturada alarmların kendi kalemleri var ve portal bunları şimdiye kadar hiçbir şeye
bağlamıyordu; yalnızca "CloudWatch alarmı" diye etiketliyordu. Oysa alarm ücreti
**metrik sorgusundan bağımsız, sabit bir var olma ücretidir**: alarm hiç çalmasa,
hiç kimse bakmasa, eylemi bile tanımlı olmasa da her ay aynı para ödenir.

Üç kural, kaynak denetimi sayfasıyla aynı:

1. **Birim fiyat uydurulmaz.** Her sınıfın fiyatı gerçek faturadan türetilir: ilgili
   kullanım tipinin tutarı ÷ miktarı. Bölge öneki (``EUC1-``) yok sayıldığı için
   sonuç bölgeler arası harmanlanmış **fiili** orandır — liste fiyatı değil.
2. **"Karşılığı yok" iddiası ölçümle gelir.** Her alarmın son 30 gündeki durum
   geçişleri okunur. Hiç ALARM'a geçmemiş olmak tek başına "gereksiz" demek değildir
   (bir alarmın hiç çalmaması iyi haber de olabilir), bu yüzden bu bulgu sarı
   etiketlenir; kırmızı olanlar ölçülmüş bozukluklardır (veri gelmiyor, eylem yok).
3. **Ölçümün kendi bedeli yazılır.** Alarm listesi ve geçmişi CloudWatch API çağrısıdır
   (1000 istek $0,01); yapılan çağrı sayısı ve tutarı yanıtta döner.

Fatura kalemi → alarm sınıfı eşlemesi:
  CW:AlarmMonitorUsage           metrik alarmı (alarm başına aylık ücret)
  CW:MetricInsightAlarmUsage     Metrics Insights (SQL) alarmı
  CW:CompositeAlarmMonitorUsage  bileşik alarm

``CW:MetricMonitorUsage`` bu listede YOK: o kalem alarm değil, uygulamaların
CloudWatch'a yazdığı **özel metriklerin** ücretidir (bkz. awscost.py etiketi).
Önce yanlışlıkla "yüksek çözünürlüklü alarm" diye eşlenmişti; ölçüm bunu çürüttü
(hesapta period < 60 sn olan tek bir alarm yokken kalem $12 yazıyordu).
"""
from __future__ import annotations

import asyncio
import time
from datetime import date, datetime, timedelta, timezone
from typing import Any

from . import config

LOOKBACK_DAYS = 30
HISTORY_PAGES = 40          # geçmiş sayfası üst sınırı: ölçüm maliyeti öngörülebilir kalsın
API_USD_PER_1K = 0.01       # CloudWatch API isteği (CW:Requests)

# Alarm ücretleri bölgeye göre neredeyse değişmediği için sınıf fiyatı bütün
# bölgelerden harmanlanmış olarak türetilir; taranan bölgeler ise şunlar.
def _regions() -> list[str]:
    out = [config.AWS_REGION, "us-east-1"]
    return list(dict.fromkeys(r for r in out if r))


CLASSES = {
    "standart": {
        "usage": "CW:AlarmMonitorUsage",
        "label": "metrik alarmı",
        "note": "Tek bir metriği izleyen sıradan alarm. Ücret alarm başınadır; "
                "period'u değiştirmek bu ücreti düşürmez, silmek düşürür.",
    },
    "insights": {
        "usage": "CW:MetricInsightAlarmUsage",
        "label": "Metrics Insights alarmı",
        "note": "SQL benzeri sorguyla tanımlanmış alarm. Faturadaki miktar alarm sayısından "
                "fazla çıkıyor: ölçüme göre alarm başına ~14 birim, yani kalem büyük ihtimalle "
                "sorgunun incelediği metrik sayısını sayıyor. Bu yüzden tutar alarmlara dağıtılmaz.",
    },
    "bilesik": {
        "usage": "CW:CompositeAlarmMonitorUsage",
        "label": "bileşik alarm",
        "note": "Başka alarmları mantıksal olarak birleştirir. Kendi ücreti vardır ama "
                "gürültüyü azaltmak için genelde karşılığını verir.",
    },
}


def _session():
    import boto3

    p = config.COST_AWS_PROFILE
    return boto3.Session(profile_name=p) if p else boto3.Session()


def _rate(items: list[dict], usage: str) -> tuple[float, float, float]:
    """(tutar, miktar, birim fiyat). Bölge öneki (EUC1-…) yok sayılır."""
    cost = qty = 0.0
    for i in items:
        ut = i.get("usage_type") or ""
        if ut.endswith(usage) or ut == usage:
            cost += i.get("cost") or 0.0
            qty += i.get("quantity") or 0.0
    return round(cost, 4), qty, (cost / qty if qty else 0.0)


def _is_insights(a: dict) -> bool:
    """Metrics Insights alarmı: metrik dizisinde SELECT içeren bir ifade var."""
    for m in a.get("Metrics") or []:
        expr = (m.get("Expression") or "").strip().upper()
        if expr.startswith("SELECT"):
            return True
    return False


def _period(a: dict) -> int | None:
    if a.get("Period"):
        return int(a["Period"])
    for m in a.get("Metrics") or []:
        st = m.get("MetricStat") or {}
        if st.get("Period"):
            return int(st["Period"])
    return None


def _classify(a: dict, composite: bool) -> str:
    """Alarmın faturalandığı sınıf. Period'a BAKILMAZ: yüksek çözünürlük ayrı bir
    kalem değil (o eşleme ölçümle çürütüldü, bkz. modül başlığı)."""
    if composite:
        return "bilesik"
    if _is_insights(a):
        return "insights"
    return "standart"


def _what(a: dict, composite: bool) -> str:
    """Alarmın neye baktığının insan okunur hali."""
    if composite:
        return (a.get("AlarmRule") or "").strip()[:300] or "kural okunamadı"
    if a.get("MetricName"):
        ns = a.get("Namespace") or "?"
        stat = a.get("Statistic") or a.get("ExtendedStatistic") or "Average"
        dims = " · ".join(f"{d['Name']}={d['Value']}" for d in (a.get("Dimensions") or []))
        base = f"{ns} / {a['MetricName']} ({stat})"
        return f"{base}  [{dims}]" if dims else f"{base}  [boyut yok]"
    for m in a.get("Metrics") or []:
        if m.get("Expression"):
            return f"ifade: {m['Expression'][:240]}"
    return "metrik okunamadı"


def _threshold(a: dict) -> str:
    op, th = a.get("ComparisonOperator"), a.get("Threshold")
    if not op or th is None:
        return ""
    sign = {"GreaterThanThreshold": ">", "GreaterThanOrEqualToThreshold": ">=",
            "LessThanThreshold": "<", "LessThanOrEqualToThreshold": "<="}.get(op, op)
    return f"{sign} {th:g}"


def _history(cw, start: datetime) -> tuple[dict[str, dict[str, Any]], int]:
    """Alarm adı → {alarm_gecisi, son_gecis}. Tek seferde bütün hesabın geçmişi okunur:
    alarm başına ayrı çağrı yapmak yüzlerce istek demek olurdu."""
    seen: dict[str, dict[str, Any]] = {}
    calls = 0
    token = None
    for _ in range(HISTORY_PAGES):
        kw: dict[str, Any] = {"HistoryItemType": "StateUpdate", "StartDate": start,
                              "EndDate": datetime.now(timezone.utc), "MaxRecords": 100}
        if token:
            kw["NextToken"] = token
        res = cw.describe_alarm_history(**kw)
        calls += 1
        for h in res.get("AlarmHistoryItems") or []:
            name = h.get("AlarmName")
            if not name:
                continue
            rec = seen.setdefault(name, {"alarm_transitions": 0, "last": None, "updates": 0})
            rec["updates"] += 1
            summary = h.get("HistorySummary") or ""
            if "to ALARM" in summary:
                rec["alarm_transitions"] += 1
                ts = h.get("Timestamp")
                if ts and (rec["last"] is None or ts > rec["last"]):
                    rec["last"] = ts
        token = res.get("NextToken")
        if not token:
            break
    return seen, calls


def _collect_region(session, region: str, rates: dict[str, float]) -> tuple[list[dict], int]:
    cw = session.client("cloudwatch", region_name=region)
    start = datetime.now(timezone.utc) - timedelta(days=LOOKBACK_DAYS)
    calls = 0

    metric_alarms: list[dict] = []
    composite_alarms: list[dict] = []
    token = None
    while True:
        kw: dict[str, Any] = {"MaxRecords": 100}
        if token:
            kw["NextToken"] = token
        res = cw.describe_alarms(**kw)
        calls += 1
        metric_alarms += res.get("MetricAlarms") or []
        composite_alarms += res.get("CompositeAlarms") or []
        token = res.get("NextToken")
        if not token:
            break

    hist, hcalls = _history(cw, start)
    calls += hcalls

    rows: list[dict] = []
    for a, composite in [(x, False) for x in metric_alarms] + [(x, True) for x in composite_alarms]:
        name = a.get("AlarmName") or "?"
        cls = _classify(a, composite)
        h = hist.get(name) or {"alarm_transitions": 0, "last": None, "updates": 0}
        state = a.get("StateValue") or "?"
        actions = (a.get("AlarmActions") or []) + (a.get("OKActions") or []) \
            + (a.get("InsufficientDataActions") or [])

        flags: list[str] = []
        if a.get("ActionsEnabled") is False:
            flags.append("eylem kapali")
        if not actions:
            flags.append("eylem yok")
        if state == "INSUFFICIENT_DATA":
            flags.append("veri gelmiyor")
        if h["alarm_transitions"] == 0:
            flags.append("hic calmadi")
        if state == "ALARM" and h["alarm_transitions"] <= 1:
            flags.append("surekli alarmda")

        if h["updates"] == 0:
            evidence = (f"Son {LOOKBACK_DAYS} günde hiç durum değişikliği kaydı yok; "
                        f"şu anki durum {state}.")
        else:
            last = h["last"].strftime("%d.%m.%Y") if h["last"] else "—"
            evidence = (f"Son {LOOKBACK_DAYS} günde {h['updates']} durum değişikliği, "
                        f"bunların {h['alarm_transitions']} tanesi ALARM'a geçiş"
                        + (f" (sonuncusu {last})." if h["alarm_transitions"] else "."))

        rate = rates.get(cls, 0.0)
        rows.append({
            "name": name,
            "region": region,
            "klass": cls,
            "class_label": CLASSES[cls]["label"],
            "state": state,
            "period_s": _period(a),
            "what": _what(a, composite),
            "threshold": _threshold(a),
            "actions": len(actions),
            "alarm_transitions": h["alarm_transitions"],
            "state_updates": h["updates"],
            "usd_month": round(rate, 4),
            "basis": (f"faturadan {CLASSES[cls]['usage']} birim fiyatı ${rate:.4f}/alarm-ay"
                      if rate else f"{CLASSES[cls]['usage']} faturada görünmüyor"),
            "evidence": evidence,
            "note": CLASSES[cls]["note"],
            "flags": flags,
        })
    return rows, calls


def _collect(rates: dict[str, float], bill_total: dict[str, float],
             bill_qty: dict[str, float], period: str | None,
             elapsed: float = 1.0) -> dict[str, Any]:
    session = _session()
    rows: list[dict] = []
    errors: list[dict] = []
    calls = 0
    for region in _regions():
        try:
            r, c = _collect_region(session, region, rates)
            rows += r
            calls += c
        except Exception as exc:  # noqa: BLE001 — bölge okunamazsa sayfa sebebini yazar
            errors.append({"region": region, "reason": f"{type(exc).__name__}: {str(exc)[:200]}"})

    if not rows and errors:
        return {"available": False, "reason": errors[0]["reason"], "errors": errors}

    rows.sort(key=lambda r: (-r["usd_month"], r["name"]))
    flagged = [r for r in rows if r["flags"]]
    by_class: dict[str, dict[str, Any]] = {}
    for k, meta in CLASSES.items():
        got = [r for r in rows if r["klass"] == k]
        qty = bill_qty.get(k, 0.0)
        # Kısmi ayda fatura miktarı o güne kadarkidir: bugünkü alarm sayısını aynı
        # oranla küçültmeden kıyaslamak elma ile armut olur.
        expected = len(got) * elapsed
        ratio = (qty / expected) if expected else None
        by_class[k] = {
            "label": meta["label"],
            "usage_type": meta["usage"],
            "note": meta["note"],
            "count": len(got),
            "unit_usd": round(rates.get(k, 0.0), 4),
            "usd_month": round(sum(r["usd_month"] for r in got), 2),
            "bill_usd": round(bill_total.get(k, 0.0), 2),
            # Faturadaki alarm-ay miktarı: bugünküyle kıyaslamak için.
            "bill_alarm_months": round(qty, 1),
            "expected_alarm_months": round(expected, 1),
            # Fatura miktarı gerçekten "alarm başına bir birim" mi? Oran 1'e yakınsa evet;
            # değilse o kalem başka bir şey sayıyor (ör. alarmın incelediği metrik sayısı)
            # ve portal o tutarı alarmlara BÖLMEZ — uydurmaktansa açıkta bırakır.
            "per_alarm": ratio is not None and 0.75 <= ratio <= 1.25,
            "qty_ratio": round(ratio, 2) if ratio is not None else None,
        }

    measured = round(sum(r["usd_month"] for r in rows), 2)
    billed = round(sum(bill_total.values()), 2)
    billed_alarms = round(sum(bill_qty.values()), 1)
    return {
        "available": True,
        "fetched_at": int(time.time() * 1000),
        "window_days": LOOKBACK_DAYS,
        "regions": _regions(),
        "alarms": rows,
        "classes": by_class,
        "errors": errors,
        "api_calls": calls,
        "api_usd": round(calls / 1000 * API_USD_PER_1K, 4),
        "period": period,
        "elapsed": round(elapsed, 3),
        # Faturası alarm başına doğrulanamayan kalemler: tutarları alarmlara dağıtılmaz.
        "unattributed": [
            {"usage_type": v["usage_type"], "label": v["label"], "bill_usd": v["bill_usd"],
             "bill_alarm_months": v["bill_alarm_months"], "count": v["count"],
             "qty_ratio": v["qty_ratio"]}
            for v in by_class.values() if not v["per_alarm"] and v["bill_usd"]
        ],
        "summary": {
            "alarms": len(rows),
            "usd_month": measured,
            "billed_usd_month": billed,
            # Faturadaki miktar "alarm-ay" cinsindendir: o dönemde kaç alarmın kaç ay
            # faturalandığı. Bugün duran alarm sayısıyla farkı, dönemden bu yana
            # eklenen/silinen alarmları gösterir — hata değil, zaman farkıdır.
            "billed_alarm_months": billed_alarms,
            "drift_usd": round(billed - measured, 2),
            "drift_alarms": round(billed_alarms - len(rows), 1),
            "flagged": len(flagged),
            "flagged_usd": round(sum(r["usd_month"] for r in flagged), 2),
            "never_fired": sum(1 for r in rows if "hic calmadi" in r["flags"]),
            "no_actions": sum(1 for r in rows if "eylem yok" in r["flags"]),
            "insufficient": sum(1 for r in rows if "veri gelmiyor" in r["flags"]),
            # Period'u 60 sn altında olan alarmlar: ücreti değiştirmez ama daha sık
            # değerlendirildiği için metrik sorgusu tarafına yazar. Bilgi olarak durur.
            "sub_minute": sum(1 for r in rows if (r["period_s"] or 60) < 60),
        },
    }


def periods(bill: dict | None) -> list[dict[str, Any]]:
    """Faturada hangi dönemler var. Sayfa bunu tarih filtresi olarak gösterir."""
    out = []
    for m in ((bill or {}).get("months") or []):
        out.append({"start": m.get("start"), "end": m.get("end"),
                    "partial": bool(m.get("partial")), "total": m.get("total")})
    out.sort(key=lambda x: x["start"] or "", reverse=True)
    return out


def _elapsed(month: dict[str, Any]) -> float:
    """Dönemin ne kadarı faturalanmış (0–1). Tam ay 1.0; devam eden ay için gün oranı.

    Fatura miktarı "alarm-ay" cinsinden olduğu için kısmi ayda doğal olarak küçüktür;
    bugünkü alarm sayısıyla kıyaslarken aynı oranla küçültmek gerekir.
    """
    try:
        start = date.fromisoformat(month["start"])
        end = date.fromisoformat(month["end"])
    except Exception:  # noqa: BLE001 — tarih okunamazsa tam ay varsayılır
        return 1.0
    total = (end - start).days or 1
    if not month.get("partial"):
        return 1.0
    done = (min(date.today(), end) - start).days
    return max(0.0, min(1.0, done / total))


def _pick(bill: dict | None, period: str | None) -> dict[str, Any] | None:
    """İstenen dönem; verilmemişse son TAM ay.

    Dönem seçilebilir olmalı, çünkü alarm listesi her zaman **bugünün** gerçeğidir;
    hangi faturayla kıyaslandığı kullanıcının kararıdır. İçinde bulunulan ay da
    seçilebilir — miktar o güne kadarki alarm-ay olduğu için birim fiyat yine doğrudur.
    """
    months = (bill or {}).get("months") or []
    if period:
        for m in months:
            if m.get("start") == period:
                return m
        return None
    return (bill or {}).get("last_full") or (months[-1] if months else None)


async def overview(bill: dict | None = None, period: str | None = None) -> dict[str, Any]:
    """Birim fiyatlar gerçek faturadan türetilir; fatura okunamıyorsa sayfa bunu söyler."""
    month = _pick(bill, period)
    items = (month or {}).get("items") or []
    if not items:
        known = ", ".join(p["start"] for p in periods(bill) if p["start"]) or "yok"
        return {"available": False,
                "periods": periods(bill),
                "reason": (f"«{period}» dönemi faturada bulunamadı. Okunabilen dönemler: {known}."
                           if period else
                           "Fatura okunamadığı için alarm birim fiyatları türetilemedi. "
                           "Birim fiyat liste fiyatından varsayılmaz.")}
    rates: dict[str, float] = {}
    totals: dict[str, float] = {}
    qtys: dict[str, float] = {}
    for k, meta in CLASSES.items():
        cost, qty, rate = _rate(items, meta["usage"])
        rates[k], totals[k], qtys[k] = rate, cost, qty
    try:
        data = await asyncio.to_thread(_collect, rates, totals, qtys, month.get("start"),
                                       _elapsed(month))
    except Exception as exc:  # noqa: BLE001 — yetki yoksa sayfa açıklama gösterir
        return {"available": False, "periods": periods(bill),
                "reason": f"Alarmlar okunamadı: {type(exc).__name__}: {str(exc)[:200]}"}
    data["periods"] = periods(bill)
    data["period_partial"] = bool(month.get("partial"))
    return data
