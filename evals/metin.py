"""Metinden sayı ayrıştırma ve ad eşleme — eval'in en hassas kısmı.

İki farklı kaynaktan sayı okunuyor ve ikisi farklı biçim konuşuyor:

    tool çıktısı (pandas/DuckDB) : 4007887.57 · 4.007888e+06 · 0.422298
    model raporu (Türkçe)        : 4.007.887,57 · 4,0 mn · %42,2 · 500 bin

Belirsiz durumlar BİLEREK iki aday üretir: "1,250" İngilizcede bin iki yüz
elli, Türkçede bir virgül yirmi beş; "4.235" Türkçede dört bin iki yüz otuz
beş, İngilizcede dört virgül iki. Hangisi olduğunu bağlam bilmeden seçmek
yanlış alarm ya da kaçırma üretir; eşleme adaylardan biri tutarsa kabul eder.
"""

from __future__ import annotations

import math
import re
from dataclasses import dataclass

from backend.ingest.normalize import slug

# Sayı jetonu: işaret, rakam grupları (. veya , ile), ondalık, bilimsel üs.
# Boşluk binlik ayıracı ALINMIYOR: "2023 6000" iki ayrı sayıdır (bkz. hata #31).
_SAYI = re.compile(
    r"(?<![\w.,])"                       # bir kelimenin/sayının ortasından başlama
    r"(?P<isaret>[-−–])?"
    r"(?P<govde>\d+(?:[.,]\d+)*)"
    r"(?P<us>[eE][+-]?\d+)?"
    r"(?:\s*(?P<carpan>milyar|milyon|mlyr|mn|mr|bin|k)\b)?",
    re.IGNORECASE,
)

_CARPANLAR = {
    "bin": 1e3, "k": 1e3,
    "mn": 1e6, "milyon": 1e6,
    "mr": 1e9, "mlyr": 1e9, "milyar": 1e9,
}

_UCLU_NOKTA = re.compile(r"^\d{1,3}(\.\d{3})+$")
_UCLU_VIRGUL = re.compile(r"^\d{1,3}(,\d{3})+$")


@dataclass(frozen=True)
class Aday:
    """Bir sayı jetonunun olası bir yorumu."""

    deger: float
    adim: float  # yuvarlama payı: "4,2 mn" → ±0,05 mn; "1.234" → ±0,5

    def yakin(self, hedef: float, goreli: float = 0.005, *, yuvarlama: bool = True) -> bool:
        """Bu yazım hedefi temsil edebilir mi?

        İki ölçüt, biri tutarsa yeter:
          · yuvarlama: "4,2 mn" yazan biri 4.150.000-4.250.000 arasını kastedebilir
          · göreli tolerans: küçük hesaplama farkları (varsayılan %0,5)

        `yuvarlama=False`: bu yazım KAYNAK, hedef ondan türetildiği iddia
        edilen sayı. Kaynakta yuvarlanmış "%9" yazıyorsa ondan "9,2" gibi
        daha hassas bir sayı TÜRETİLEMEZ — yuvarlama payı ters yönde
        uygulanırsa kafadan söylenmiş sayı "kaynaklı" görünür (test bunu yakaladı).
        """
        fark = abs(self.deger - hedef)
        if yuvarlama and fark <= self.adim * 1.0001:
            return True
        return fark <= goreli * abs(hedef) or fark < 1e-9


def _yorumlar(govde: str) -> list[tuple[float, int]]:
    """Gövdeyi olası (değer, ondalık hane sayısı) çiftlerine çevirir."""
    if "." in govde and "," in govde:
        if govde.rfind(",") > govde.rfind("."):       # 1.234,56 → Türkçe
            tam, _, kesir = govde.replace(".", "").partition(",")
        else:                                          # 1,234.56 → İngilizce
            tam, _, kesir = govde.replace(",", "").partition(".")
        return [(float(f"{tam}.{kesir or 0}"), len(kesir))]

    if "," in govde:
        if _UCLU_VIRGUL.match(govde):                  # 1,250 → belirsiz
            return [(float(govde.replace(",", "")), 0),
                    (float(govde.replace(",", ".", 1)) if govde.count(",") == 1 else math.nan,
                     len(govde.split(",")[-1]))]
        tam, _, kesir = govde.partition(",")           # 42,2 → Türkçe ondalık
        if "," in kesir:
            return []
        return [(float(f"{tam}.{kesir}"), len(kesir))]

    if "." in govde:
        if _UCLU_NOKTA.match(govde):                   # 4.235 / 4.235.120 → belirsiz
            adaylar = [(float(govde.replace(".", "")), 0)]
            if govde.count(".") == 1:
                adaylar.append((float(govde), len(govde.split(".")[1])))
            return adaylar
        tam, _, kesir = govde.partition(".")           # 4007887.57 → İngilizce ondalık
        if "." in kesir:
            return []
        return [(float(govde), len(kesir))]

    return [(float(govde), 0)]


def sayilari_cikar(metin: str) -> list[list[Aday]]:
    """Metindeki her sayı jetonu için olası yorumların listesi."""
    sonuc: list[list[Aday]] = []
    for m in _SAYI.finditer(metin or ""):
        govde = m.group("govde")
        isaret = -1.0 if m.group("isaret") else 1.0
        carpan = _CARPANLAR.get((m.group("carpan") or "").lower(), 1.0)

        if m.group("us"):
            try:
                deger = float(govde.replace(",", ".") + m.group("us"))
            except ValueError:
                continue
            # Bilimsel gösterimde hane sayısı mantisten: 4.007888e+06 → 6 hane
            hane = len(govde.split(".")[-1]) if "." in govde else 0
            adim = 0.5 * 10 ** (int(m.group("us")[1:]) - hane)
            sonuc.append([Aday(isaret * deger, adim)])
            continue

        adaylar = []
        for deger, hane in _yorumlar(govde):
            if math.isnan(deger):
                continue
            adaylar.append(Aday(isaret * deger * carpan, 0.5 * 10 ** (-hane) * carpan))
        if adaylar:
            sonuc.append(adaylar)
    return sonuc


def sayi_var_mi(
    metin: str,
    hedef: float,
    *,
    yuzde: bool = False,
    goreli: float = 0.005,
    yuvarlama: bool = True,
) -> bool:
    """Metinde hedefe karşılık gelen bir sayı geçiyor mu?

    `yuzde=True`: hedef 42.2 (%) ise metindeki 0.422 de kabul (oran ↔ yüzde).
    `yuvarlama`: metin hedefin YUVARLANMIŞ hali olabilir mi (rapor: evet;
    kaynak tool çıktısı: hayır — bkz. Aday.yakin).
    """
    hedefler = [hedef]
    if yuzde:
        hedefler += [hedef / 100, hedef * 100]
    for jeton in sayilari_cikar(metin):
        for aday in jeton:
            if any(aday.yakin(h, goreli, yuvarlama=yuvarlama) for h in hedefler):
                return True
    return False


# ── ad eşleme ───────────────────────────────────────────────────


def ad(deger: object) -> str:
    """Kırılım değerini karşılaştırılabilir biçime getirir.

    'İç Anadolu' ≡ 'ic_anadolu' ≡ 'IÇ ANADOLU'. Türkçe İ/ı tuzağı
    normalize.slug'da çözülü (bkz. test_normalize).

    DİKKAT: slug KOLON ADI için yazıldı ve rakamla başlayan metnin başına
    "c" ekliyor (tanımlayıcı rakamla başlayamaz): "10053" → "c10053".
    Eşlemede bu, "Müşteri 10053" içinde 10053'ü bulamamak demek (A6 yıllar,
    A8 müşteri no). Burada o önek geri alınıyor.
    """
    s = slug(str(deger), fallback="")
    if len(s) > 1 and s[0] == "c" and s[1].isdigit() and str(deger).strip()[:1].isdigit():
        s = s[1:]
    return s


def ad_geciyor_mu(metin_slug: str, deger: object) -> bool:
    """Slug'lanmış metinde değer TAM kelime olarak geçiyor mu?

    Alt çizgi sınırı şart: '10045' aranırken '100450' eşleşmesin.
    """
    hedef = ad(deger)
    if not hedef:
        return False
    return re.search(rf"(?:^|_){re.escape(hedef)}(?:_|$)", metin_slug) is not None


_CUMLE_SONU = re.compile(r"(?<=[.!?;])\s+|\n+")


def cumleler(metin: str) -> list[str]:
    """Raporu cümlelere/maddelere böler.

    Nokta Türkçe sayılarda binlik ayıracıdır (4.235.120); bölme sadece
    noktadan SONRA boşluk varsa yapılır, sayının içinden geçmez.
    """
    return [c.strip() for c in _CUMLE_SONU.split(metin or "") if c and c.strip()]
