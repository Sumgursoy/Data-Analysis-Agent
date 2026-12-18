"""Kişisel veri (PII) dedektörleri — KVKK maskelemesinin gözü.

Beş tür: TCKN, IBAN, KART, TELEFON, EPOSTA.

Neden sağlama kontrolü: veri analizinde her yer sayı dolu (sipariş no,
tutar, müşteri no). "11 haneli sayı = TC kimlik" deseni yanlış alarm
yağdırırdı; maskelenen bir tutar ise analizi bozar. Bu yüzden:
  TCKN  → resmi algoritma (10. ve 11. hane sağlaması) — rastgele 11 hanenin
          ~%1'i geçer
  IBAN  → mod-97 (ISO 13616) — rastgele dizinin ~%1'i geçer
  KART  → Luhn + kart ağı ön eki (2-6, 9)
  TELEFON → TR biçimi: mobil 5xx (ön eksiz de), sabit hat yalnız 0/+90 ile
  EPOSTA → biçim

BİLİNEN SINIRLAR (README'de de yazılı):
  - İsim/adres tespiti YOK (bunun için NER modeli gerekir).
  - Sağlaması tutmayan TCKN maskelenmez — bilinçli takas: yazım hatalı bir
    numarayı kaçırmak, binlerce tutarı yanlışlıkla maskelemekten iyidir.
  - Yalnız TR IBAN'ı aranır.
"""

from __future__ import annotations

import re
from dataclasses import dataclass

TURLER = ("TCKN", "IBAN", "KART", "TELEFON", "EPOSTA")

# Sayının bir parçası değil: önünde rakam / "rakam+ayraç" yok, arkasında
# rakam / "ayraç+rakam" (ondalık) yok. 12345678901.5 bir TCKN değildir.
_ON = r"(?<!\d)(?<!\d[.,])"
_ARKA = r"(?!\d)(?![.,]\d)"

_TCKN = re.compile(_ON + r"[1-9]\d{10}" + _ARKA)
_IBAN = re.compile(r"(?<![A-Za-z0-9])[Tt][Rr]\d{2}(?: ?\d{4}){5} ?\d{2}" + _ARKA)
_KART = re.compile(_ON + r"(?:\d[ -]?){12,18}\d" + _ARKA)
_ULKE = r"(?:\+90[\s.-]?|0090[\s.-]?|0[\s.-]?)"
_DORT = r"\)?[\s.-]?\d{3}[\s.-]?\d{2}[\s.-]?\d{2}"
_MOBIL = re.compile(_ON + r"\(?" + _ULKE + r"?\(?5[03456]\d" + _DORT + _ARKA)
_SABIT = re.compile(_ON + r"\(?" + _ULKE + r"\(?[2-4]\d{2}" + _DORT + _ARKA)
_EPOSTA = re.compile(
    r"(?<![\w.+%-])[A-Za-z0-9._%+-]+@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}(?![\w-])"
)


# KIRPILMIŞ değerler. ÖLÇÜLDÜ (2026-12-19, G verisi): şema kartının önizlemesi
# hücreleri 24, SQL sonucu 32, kolon örnekleri 16 karaktere kırpıyor →
# "selin.celik24@hotmail...", "TR9677674029518750011...", "+90 505 397 73 …".
# Bunlar tam biçimde olmadığı için yukarıdaki desenlere uymuyor ve YARIM
# HALİYLE dış modele gidiyordu. Kırpılmış değerin modele faydası yok → geri
# çevrilmeyen tek bir işaretle ([EPOSTA_KISMI]) değiştirilir.
_UC_NOKTA = r"(?:\.\.\.|…)"
_KISMI = [
    ("EPOSTA", re.compile(r"(?<![\w.+%-])[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]*" + _UC_NOKTA)),
    ("IBAN", re.compile(r"(?<![A-Za-z0-9])[Tt][Rr]\d{2}[\d ]{6,}" + _UC_NOKTA)),
    ("TELEFON", re.compile(_ON + r"\(?(?:\+90|0090|0)[\s.-]?\(?[2-5]\d{2}\)?[\d\s.-]{2,}" + _UC_NOKTA)),
]
KISMI_EK = "_KISMI"


@dataclass(frozen=True)
class Bulgu:
    tur: str
    deger: str
    bas: int
    son: int


def _rakamlar(s: str) -> str:
    return "".join(c for c in s if c.isdigit())


def tckn_gecerli(s: str) -> bool:
    d = [int(c) for c in _rakamlar(s)]
    if len(d) != 11 or d[0] == 0:
        return False
    on = ((d[0] + d[2] + d[4] + d[6] + d[8]) * 7 - (d[1] + d[3] + d[5] + d[7])) % 10
    return on == d[9] and sum(d[:10]) % 10 == d[10]


def iban_gecerli(s: str) -> bool:
    duz = s.replace(" ", "").upper()
    if not re.fullmatch(r"[A-Z]{2}\d{2}[A-Z0-9]{11,30}", duz):
        return False
    dizilim = duz[4:] + duz[:4]
    sayi = "".join(str(int(c, 36)) for c in dizilim)
    return int(sayi) % 97 == 1


def luhn_gecerli(s: str) -> bool:
    d = [int(c) for c in _rakamlar(s)]
    if not 13 <= len(d) <= 19:
        return False
    toplam = 0
    for i, x in enumerate(reversed(d)):
        if i % 2 == 1:
            x *= 2
            if x > 9:
                x -= 9
        toplam += x
    return toplam % 10 == 0


def anahtar(tur: str, deger: str) -> str:
    """Aynı kişiyi farklı yazımlarda tanımak için normal biçim.

    "0532 123 45 67" ile "+90 532 1234567" aynı numaradır → aynı takma ad.
    """
    if tur == "EPOSTA":
        return deger.lower()
    if tur == "IBAN":
        return deger.replace(" ", "").upper()
    if tur == "TELEFON":
        return _rakamlar(deger)[-10:]
    return _rakamlar(deger)


def _adaylar(metin: str):
    for m in _IBAN.finditer(metin):
        if iban_gecerli(m.group()):
            yield Bulgu("IBAN", m.group(), m.start(), m.end())
    for m in _KART.finditer(metin):
        rakam = _rakamlar(m.group())
        if rakam[0] in "234569" and luhn_gecerli(rakam):
            yield Bulgu("KART", m.group(), m.start(), m.end())
    for m in _TCKN.finditer(metin):
        if tckn_gecerli(m.group()):
            yield Bulgu("TCKN", m.group(), m.start(), m.end())
    for desen in (_MOBIL, _SABIT):
        for m in desen.finditer(metin):
            if len(_rakamlar(m.group())) >= 10:
                yield Bulgu("TELEFON", m.group(), m.start(), m.end())
    for m in _EPOSTA.finditer(metin):
        yield Bulgu("EPOSTA", m.group(), m.start(), m.end())
    if "..." in metin or "…" in metin:
        for tur, desen in _KISMI:
            for m in desen.finditer(metin):
                yield Bulgu(tur + KISMI_EK, m.group(), m.start(), m.end())


def bul(metin: str) -> list[Bulgu]:
    """Metindeki kişisel verileri bulur; çakışmada uzun olan kazanır.

    Örn. bir IBAN'ın içindeki 11 hane TCKN sağlamasını tesadüfen tutabilir;
    IBAN daha uzun olduğu için o kazanır, içindeki parça ayrıca sayılmaz.
    """
    if not metin or not (any(c.isdigit() for c in metin) or "@" in metin):
        return []
    secilen: list[Bulgu] = []
    # Uzundan kısaya; eşit uzunlukta _adaylar sırası (IBAN > KART > TCKN > …).
    for b in sorted(_adaylar(metin), key=lambda b: -(b.son - b.bas)):
        if all(b.son <= s.bas or b.bas >= s.son for s in secilen):
            secilen.append(b)
    return sorted(secilen, key=lambda b: b.bas)
