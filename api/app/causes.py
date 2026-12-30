"""Onaylanmış kök nedenlerin hafızası.

Tek bir kuralı var ve bu kural tartışmaya kapalı: **insan onaylamadan buraya hiçbir şey
yazılmaz.** Agent'ın kendi tahminini kendi hafızasına yazması, bir kere yanıldığında o
yanlışı sonsuza kadar "geçmiş tecrübe" diye geri okuması demektir.

Geri getirme imzaya göre yapılır (``evidence.signature``), modelin hatırlamasına göre değil.
Yani hafıza modelin içinde değil, yanında durur: yarın modeli değiştirirsen hafıza kalır.

Çürütülen hipotezler de saklanır. "Bu değildi" bilgisi, "buydu" kadar kıymetli: ekibin aynı
yoldan ikinci kez gitmesini engeller.
"""

from __future__ import annotations

import time
from typing import Any

from . import config, store

DOC = "causes"
KEEP = 400  # gün; bir yıllık mevsimsel tekrarı görebilmek için


async def state() -> dict[str, Any]:
    return await store.get(DOC)


async def recall(sig: str) -> dict | None:
    """Bu imzayla daha önce onaylanmış bir sebep var mı?"""
    return (await store.get(DOC)).get(sig)




async def remember(sig: str, *, cause: str, correct: bool, by: str | None,
                   incident_id: str, evidence_ids: list[str], rejected: list[str],
                   summary: str = "") -> dict:
    """İnsanın verdiği hükmü yazar. ``correct=False`` ise ``cause`` insanın yazdığı asıl sebeptir."""
    cause = (cause or "").strip()
    if not cause:
        raise ValueError("Sebep boş olamaz")
    now = int(time.time() * 1000)

    def fn(d: dict) -> None:
        prev = d.get(sig) or {}
        hist = list(prev.get("history") or [])
        if prev.get("cause"):
            hist.insert(0, {"cause": prev["cause"], "at": prev.get("confirmed_at"), "by": prev.get("confirmed_by")})
        d[sig] = {
            "cause": cause[:1000],
            "agent_was_right": bool(correct),
            "confirmed_by": by,
            "confirmed_at": now,
            "incident_id": incident_id,
            "evidence_ids": evidence_ids[:40],
            "rejected_hypotheses": rejected[:20],
            "summary": summary[:400],
            "seen": int(prev.get("seen") or 0) + 1,
            "history": hist[:5],
        }
        cut = now - KEEP * 86_400_000
        for k in [k for k, v in d.items() if int(v.get("confirmed_at") or 0) < cut]:
            d.pop(k)

    return (await store.update(DOC, fn))[sig]


def prompt_block(hit: dict | None) -> str:
    """Geçmiş onaylı sebebi prompt'a beyan (declared) olarak ekler.

    Bilerek "declared": insanın geçmişte söylediği şey, bu olay için kanıt değildir.
    Modele bunu kanıt diye verirsek, benzer görünen ama başka sebebi olan olayda
    eski cevabı kopyalar. Nereye bakacağını söyler, sonucu söylemez.
    """
    if not hit:
        return ""
    lines = ["", "Geçmiş: bu imzayla aynı olay daha önce yaşandı ve insan sebebi onayladı.",
             f"- Onaylanmış sebep: {hit['cause']}",
             f"- Onaylayan: {hit.get('confirmed_by') or 'bilinmiyor'} · {hit.get('seen')} kez görüldü"]
    if hit.get("rejected_hypotheses"):
        lines.append(f"- Geçen sefer ELENEN sebepler: {', '.join(hit['rejected_hypotheses'])}")
    lines.append("Bu bir ipucudur, kanıt değildir. Aynı sebep olduğunu VARSAYMA; bu olayın "
                 "kanıtlarıyla doğrula ya da çürüt.")
    return "\n".join(lines)
