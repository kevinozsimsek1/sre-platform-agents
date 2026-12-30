"""Agent raporunun kanıt omurgası.

Buradaki tek amaç şu: agent'ın söylediği her cümlenin arkasında, portalın kendi topladığı
somut bir kayıt olsun. Model kanıt **üretmez**, yalnızca okur ve atıf yapar.

  - Kanıtı Python toplar (``collect``). Kaynağı, zamanı ve sınıfı bellidir.
  - Prompt modele numaralı bir kanıt tablosu verir (ev-01, ev-02, ...).
  - Model JSON döner ve her iddiasında ``cites: ["ev-03"]`` yazmak zorundadır.
  - ``review`` atıfsız iddiayı ve olmayan kanıta yapılan atfı işaretler.

Atıfsız bir iddia silinmez; "dayanaksız" diye işaretlenir ve arayüzde öyle görünür.
Sessizce atmak, hatayı gizlemek olurdu; asıl istenen görünür olması.

Kanıt sınıfları (SRE kanıt kaydı sözleşmesiyle aynı):
  observed  portalın ölçtüğü, kaynağı gösterilebilir olgu (alert tetiklenmesi, deploy kaydı)
  declared  insanın yazdığı beyan (kural açıklaması, runbook notu) - doğru olmak zorunda değil
  inferred  portalın eşik kuralıyla veriden çıkardığı sonuç (bulgular)
  stale     elimizde var ama tazeliği şüpheli
  unknown   bakılması gereken ama veremediğimiz veri
"""

from __future__ import annotations

import hashlib
import json
import re
from dataclasses import asdict, dataclass, field
from typing import Any

CLASSES = ("observed", "declared", "inferred", "stale", "unknown")
CITE_RE = re.compile(r"\bev-(\d{1,3})\b")

# Modelin doldurması gereken alanlar. Sözleşme dar tutuldu: ne kadar çok serbest alan
# olursa model o kadar çok dolgu cümlesi üretir.
VERDICTS = ("supported", "refuted", "untested")


@dataclass(frozen=True)
class Evidence:
    """Tek bir olgu. ``id`` raporun atıf anahtarı."""

    id: str
    claim: str
    klass: str
    source: str
    collected_at: int
    confidence: str = "high"

    def line(self) -> str:
        return f"[{self.id}] ({self.klass}) {self.claim}  ← {self.source}"


@dataclass
class Report:
    """Modelin yapılandırılmış cevabı, doğrulanmış hâliyle."""

    symptom: str = ""
    symptom_cites: list[str] = field(default_factory=list)
    hypotheses: list[dict] = field(default_factory=list)
    reading: str = ""
    established: str = ""
    assumed: str = ""
    missing: str = ""
    most_informative: str = ""
    problems: list[str] = field(default_factory=list)


# ------------------------------------------------------------------ toplama


def _ms(v: Any) -> int:
    return int(v) if isinstance(v, (int, float)) else 0


def collect(inc: dict) -> list[Evidence]:
    """Olay ayrıntısından kanıt kayıtlarını çıkarır.

    Yeni veri kaynağı kullanmaz; portalın zaten gösterdiği şeyleri kanıda çevirir.
    Böylece her kanıt arayüzde de doğrulanabilir: kullanıcı aynı sayıyı sayfada görür.
    """
    out: list[Evidence] = []
    n = 0

    def add(claim: str, klass: str, source: str, at: int, conf: str = "high") -> None:
        nonlocal n
        n += 1
        out.append(Evidence(f"ev-{n:02d}", claim, klass, source, at or _ms(inc.get("start")), conf))

    # Kuralın sorgusu: tetiklenmenin neye baktığını gösterir, kanıtın kaynağı budur.
    query_of: dict[str, str] = {}
    for rd in inc.get("rules_detail", []):
        title = (rd.get("title") or "").strip()
        qs = [q.get("text") or "" for q in rd.get("queries", []) if q.get("text")]
        if title and qs:
            query_of[title] = qs[0][:300]

    # 1) Tetiklenmeler - ölçülmüş olgu.
    for e in inc.get("timeline", [])[:40]:
        title = ((e.get("rule") or {}).get("title") or "").strip()
        series = e.get("series") or "?"
        val = e.get("value")
        end = "halen açık" if not e.get("end") else "kapandı"
        val_txt = f", ölçülen değer {val}" if val not in (None, "") else ""
        add(f"'{title}' kuralı {series} serisi için tetiklendi ({end}){val_txt}",
            "observed", query_of.get(title, f"grafana alert: {title}"), _ms(e.get("start")))

    # 2) Olaydan önceki değişiklikler - zaman sırası nedenselliğin en ucuz kanıtı.
    for b in inc.get("changes", [])[:5]:
        names = ", ".join(
            f"{i.get('namespace')}/{i.get('deployment')}"
            + (f" (yeni sürüm {i.get('version')})" if i.get("kind") == "release" else " (yeniden başlatma)")
            for i in (b.get("items") or [])[:8])
        add(f"Olaydan {b.get('minutes_before')} dakika önce prod'da {b.get('deployments')} deployment değişti: {names}",
            "observed", "kubernetes pod kayıtları (değişiklik sayfası)",
            _ms(inc.get("start")) - int(b.get("minutes_before") or 0) * 60_000)

    # 3) Portalın bulguları - eşik kuralıyla çıkarılmış, yani inferred.
    for f in inc.get("findings", [])[:15]:
        add(f"Portal bulgusu, '{f.get('rule')}' kuralı: {f.get('title')}",
            "inferred", "portal eşik kuralı (analysis.py bulguları)", _ms(inc.get("start")), "medium")

    # 4) İnsanın yazdığı açıklama - beyan; doğruluğu garanti değil, o yüzden declared.
    for rd in inc.get("rules_detail", []):
        desc = (rd.get("annotations") or {}).get("description")
        if desc:
            add(f"'{(rd.get('title') or '').strip()}' kuralının açıklaması: {str(desc)[:240]}",
                "declared", "grafana kural açıklaması (insan yazmış)", _ms(inc.get("start")), "low")

    return out


def signature(inc: dict) -> str:
    """Olayın imzası: aynı şeyin tekrarını tanımak için. Zamandan bağımsız."""
    rules = sorted({((e.get("rule") or {}).get("title") or "").strip() for e in inc.get("timeline", [])})
    series = sorted({(e.get("series") or "") for e in inc.get("timeline", [])})
    raw = json.dumps({"rules": rules, "series": series[:20]}, sort_keys=True, ensure_ascii=False)
    return hashlib.sha1(raw.encode()).hexdigest()[:16]


# ------------------------------------------------------------------ prompt


CONTRACT = """
Yalnızca aşağıdaki kanıtları kullan. Kanıt tablosunda olmayan hiçbir sayı, metrik ya da
olgu uydurma. Bir şeyi bilmiyorsan "missing" alanına yaz.

Cevabını SADECE şu JSON ile ver, başka hiçbir metin ekleme:

{
  "symptom": "kullanıcıya görünen belirti, tek cümle",
  "symptom_cites": ["ev-01"],
  "hypotheses": [
    {
      "name": "kısa ad, ör. 'db baglanti havuzu'",
      "verdict": "supported | refuted | untested",
      "why": "elindeki kanıta göre neden böyle dedin, tek cümle",
      "cites": ["ev-06"],
      "next_check": "untested ise: bu hipotezi ayirt edecek olcum nedir"
    }
  ],
  "reading": "okuma: kanitlar birlikte neyi soyluyor",
  "established": "kesinlesen sey",
  "assumed": "varsaydigin sey",
  "missing": "elinde olmayan ama bu isi cozecek veri",
  "most_informative": "siradaki en bilgilendirici tek olcum"
}

Kurallar:
- verdict "supported" ya da "refuted" ise cites BOŞ OLAMAZ.
- verdict "untested" ise cites boş olmalı ve next_check dolu olmalı.
- Bir hipotezi çürüten kanıt da kanıttır; onu "refuted" olarak yaz, atlama.
- En az bir hipotezi "refuted" ya da "untested" bırakmaktan çekinme. Tek bir sebebe
  atlamak en sık yapılan hatadır.
- Zaman sırasına bak: bir şey belirtiden ÖNCE olduysa sebep olabilir, SONRA olduysa olamaz.
"""


def prompt_block(evs: list[Evidence]) -> str:
    lines = ["", "Kanıt tablosu (atıf için bu numaraları kullan):"]
    lines += [f"- {e.line()}" for e in evs]
    if not evs:
        lines.append("- (portal bu olay için kanıt toplayamadı)")
    return "\n".join(lines) + "\n" + CONTRACT


# ------------------------------------------------------------------ denetim


def _cites(v: Any) -> list[str]:
    if isinstance(v, str):
        v = [v]
    if not isinstance(v, list):
        return []
    out = []
    for x in v:
        m = CITE_RE.search(str(x))
        if m:
            out.append(f"ev-{int(m.group(1)):02d}")
    return out


def _text(v: Any, limit: int = 600) -> str:
    return str(v).strip()[:limit] if isinstance(v, (str, int, float)) else ""


def review(raw: str, evs: list[Evidence]) -> tuple[Report | None, list[str]]:
    """Modelin cevabını kanıt tablosuna karşı denetler.

    Döndürdüğü ``problems`` listesi arayüzde görünür: dayanaksız iddia gizlenmez,
    "bu cümlenin arkasında kanıt yok" diye gösterilir.
    """
    known = {e.id for e in evs}
    body = raw.strip()
    if body.startswith("```"):
        body = re.sub(r"^```[a-z]*\n|\n```$", "", body).strip()
    start, end = body.find("{"), body.rfind("}")
    if start < 0 or end <= start:
        return None, ["Model JSON döndürmedi; ham cevap aşağıda, denetlenemedi."]
    try:
        d = json.loads(body[start:end + 1])
    except json.JSONDecodeError as exc:
        return None, [f"Model bozuk JSON döndürdü ({exc.msg}); ham cevap aşağıda, denetlenemedi."]
    if not isinstance(d, dict):
        return None, ["Model beklenen nesneyi döndürmedi; ham cevap aşağıda."]

    problems: list[str] = []
    rep = Report(
        symptom=_text(d.get("symptom")),
        reading=_text(d.get("reading"), 1200),
        established=_text(d.get("established")),
        assumed=_text(d.get("assumed")),
        missing=_text(d.get("missing")),
        most_informative=_text(d.get("most_informative")),
    )

    def keep(cites: list[str], where: str) -> list[str]:
        good, bad = [], []
        for c in cites:
            (good if c in known else bad).append(c)
        if bad:
            problems.append(f"{where}: olmayan kanıta atıf yapıldı ({', '.join(sorted(set(bad)))}).")
        return good

    rep.symptom_cites = keep(_cites(d.get("symptom_cites")), "Belirti")
    if rep.symptom and not rep.symptom_cites:
        problems.append("Belirti cümlesinin arkasında kanıt atfı yok.")

    hyps = d.get("hypotheses")
    for i, h in enumerate(hyps if isinstance(hyps, list) else [], 1):
        if not isinstance(h, dict):
            continue
        name = _text(h.get("name"), 120) or f"hipotez {i}"
        verdict = str(h.get("verdict", "")).strip().lower()
        if verdict not in VERDICTS:
            verdict = "untested"
            problems.append(f"'{name}': geçersiz verdict, test edilmemiş sayıldı.")
        cites = keep(_cites(h.get("cites")), f"'{name}'")
        if verdict in ("supported", "refuted") and not cites:
            verdict = "untested"
            problems.append(f"'{name}': kanıt atfı olmadan '{h.get('verdict')}' denmiş, test edilmemiş sayıldı.")
        next_check = _text(h.get("next_check"), 300)
        if verdict == "untested" and not next_check:
            problems.append(f"'{name}': test edilmemiş ama onu ayırt edecek ölçüm yazılmamış.")
        rep.hypotheses.append({"name": name, "verdict": verdict, "why": _text(h.get("why"), 400),
                               "cites": cites, "next_check": next_check})

    if not rep.hypotheses:
        problems.append("Model hiç hipotez üretmedi.")
    elif all(h["verdict"] == "supported" for h in rep.hypotheses) and len(rep.hypotheses) > 1:
        problems.append("Bütün hipotezler 'destekleniyor' işaretlenmiş; hiçbiri elenmemiş. "
                        "Bu genelde elemeyi atlamak demektir.")

    rep.problems = problems
    return rep, problems


def as_dict(evs: list[Evidence], rep: Report | None) -> dict:
    return {"evidence": [asdict(e) for e in evs], "report": asdict(rep) if rep else None}
