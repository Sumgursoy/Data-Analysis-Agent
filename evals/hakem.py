"""LLM hakem — sayıyla ölçülemeyen iddialar için (sorular.yaml `tip: hakem`).

Kullanım alanı BİLEREK dar: sayısal doğruluk, kaynağa bağlılık ve
tutarlılık deterministik ölçülüyor. Hakem yalnızca "rapor X sonucuna
varıyor mu" gibi anlamsal kuralları değerlendirir (örn. B6: "kanallar
arasında anlamlı fark yok" diyor mu).

Hakeme körü körüne güvenilmez: plan §1.4 — 20 örnek elle etiketlenip
hakem–insan uyumu raporlanacak (evals/hakem_etiket.yaml).

İlkeler
  · Hakem modeli, test edilen modelden FARKLI olmalı (kendi cevabını
    kayırma eğilimi). rapor.py bunu zorunlu kılar.
  · Çıktı tek kelime: EVET / HAYIR. Gerekçe istenir ama karar ondan
    önce yazılır — gerekçe kararı sonradan "aklamasın".
"""

from __future__ import annotations

import re

from backend.agent.llm import LLMBackend

_SISTEM = """\
Sen bir veri analizi raporunu denetleyen titiz bir hakemsin. Sana bir \
kullanıcı sorusu, bir analistin raporu ve bir İDDİA verilecek. Görevin: \
rapor bu iddiayı karşılıyor mu?

Kurallar:
- Sadece raporda YAZANI değerlendir. Analistin ne demek istediğini tahmin etme.
- Raporun doğru olup olmadığını değil, iddiayı karşılayıp karşılamadığını yargıla.
- Belirsizse HAYIR de.

Biçim — ilk satırda SADECE karar, ikinci satırda tek cümle gerekçe:
EVET
<gerekçe>\
"""

_KARAR = re.compile(r"^\W*(EVET|HAYIR|HAYİR)\b", re.IGNORECASE)


async def karar_ver(
    backend: LLMBackend, soru: str, rapor: str, iddia: str
) -> tuple[bool | None, str]:
    """Döner: (karar, ham cevap). Karar ayrıştırılamazsa None."""
    mesajlar = [
        {"role": "system", "content": _SISTEM},
        {"role": "user", "content": (
            f"## Kullanıcı sorusu\n{soru}\n\n"
            f"## Analist raporu\n{rapor or '(rapor boş)'}\n\n"
            f"## İddia\n{iddia}"
        )},
    ]
    sonuc = await backend.complete(mesajlar, tools=None)
    m = _KARAR.match(sonuc.text or "")
    if not m:
        return None, sonuc.text or ""
    return m.group(1).upper() == "EVET", sonuc.text or ""
