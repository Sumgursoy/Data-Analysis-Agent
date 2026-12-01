"""`finish` tool'unun yapılandırılmış bulguları — şema ve doğrulama.

NEDEN VAR
─────────
Rapor sadece düzyazıyken doğruluğu ölçmenin tek yolu metinden sayı
toplamaktı. Bu, YER DEĞİŞTİRMİŞ bir cevabı doğru sayar:

    gerçek : Marmara 4,2 mn · Ege 2,1 mn
    cevap  : "Marmara 2,1 mn, Ege 4,2 mn"   ← iki sayı da "doğru değerler arasında"

Bu projede birebir yaşandı (YAPILANLAR hata #25: bir kolonun sayıları başka
kolona atfedildi). Çözüm: model her sayısal bulguyu KIRILIMIYLA birlikte
yapılandırılmış olarak da verir; eval (kırılım, değer) çiftini ölçer.

NEDEN `strict` JSON ŞEMASI DEĞİL
────────────────────────────────
1. OpenAI'ın strict modu serbest anahtarlı nesneye izin vermiyor; `kirilim`
   tam olarak öyle (`{"bolge": "Marmara", "kanal": "Online"}`).
2. Strict OpenRouter'daki açık modellerde yok. Açsaydık "şema uyumu"
   metriğinde OpenAI'a haksız avantaj verirdik. Doğrulama burada, tüm
   sağlayıcılara AYNI kural; hatalı bulgu modele geri döner ve düzeltir.
"""

from __future__ import annotations

import math
from typing import Any, Union

from pydantic import BaseModel, Field, StrictFloat, StrictInt, ValidationError, field_validator

# Kaç kez hatalı bulgu reddedilsin. Sonrasında rapor bulgusuz kabul edilir —
# zayıf bir model yüzünden analiz sonsuza kadar takılmasın (ürün önceliği).
# Eval bu durumu `bulgular_gecersiz` olarak ayrıca sayar.
MAX_RED = 2


class Bulgu(BaseModel):
    metrik: str = Field(min_length=1)
    deger: Union[StrictInt, StrictFloat]
    kirilim: dict[str, Union[str, StrictInt, StrictFloat]] = Field(default_factory=dict)
    birim: str = ""
    kaynak: str = ""

    @field_validator("deger")
    @classmethod
    def _sonlu(cls, v: float) -> float:
        if not math.isfinite(v):
            raise ValueError("sonlu bir sayı olmalı (NaN/inf olamaz)")
        return v

    @field_validator("kirilim")
    @classmethod
    def _metne(cls, v: dict) -> dict[str, str]:
        # Kırılım değerleri karşılaştırmada metin olarak eşlenir (yaş 27 → "27").
        return {str(k): str(d) for k, d in v.items()}


def dogrula(ham: Any) -> tuple[list[dict[str, Any]], str | None]:
    """Döner: (temiz bulgular, hata mesajı). Hata varsa liste boş.

    Hata mesajı MODELE gider — neyi nasıl düzelteceğini söylemeli.
    """
    if ham is None:
        return [], (
            "`bulgular` alanı eksik. Raporda verdiğin her sayısal bulguyu "
            "`bulgular` listesine de ekle (sayısal bulgu yoksa boş liste `[]` ver)."
        )
    if not isinstance(ham, list):
        return [], "`bulgular` bir LİSTE olmalı: [{\"metrik\": …, \"deger\": …, …}, …]"

    temiz: list[dict[str, Any]] = []
    hatalar: list[str] = []
    for i, oge in enumerate(ham):
        try:
            temiz.append(Bulgu.model_validate(oge).model_dump())
        except ValidationError as e:
            ayrinti = "; ".join(
                f"{'.'.join(str(p) for p in h['loc']) or 'öğe'}: {h['msg']}"
                for h in e.errors()
            )
            hatalar.append(f"bulgular[{i}] → {ayrinti}")

    if hatalar:
        return [], (
            "Bulgular geçersiz, `finish`'i düzeltip tekrar çağır.\n"
            + "\n".join(hatalar[:8])
            + "\nKural: `deger` ham SAYI olmalı (\"4,2 mn\" değil 4200000; "
            "yüzde için 42.2 ve birim \"%\"), `kirilim` metin değerli bir "
            "nesne olmalı ({\"bolge\": \"Marmara\"})."
        )
    return temiz, None
