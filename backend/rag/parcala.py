"""Markdown belgeyi aranabilir parçalara böler.

İki strateji (R3'te hangisinin daha iyi bulduğu ÖLÇÜLECEK, varsayılmayacak):
  bolum : her "## " başlığı bir parça. Bağlam bütün kalır; parça uzun olabilir.
  cumle : her cümle (belgelerde her satır bir cümle) ayrı parça. Keskin ama
          bağlamsız — bu yüzden başına belge ve bölüm başlığı eklenir.

Her parçanın metninin başına "Belge > Bölüm" başlığı yazılır: "İade" geçen
bir cümlenin, iade POLİTİKASI mı yoksa iadenin CİROYA etkisi mi olduğu
çoğu zaman sadece başlıktan anlaşılır.

Geçerlilik (R0 bulgusu): 2023 ve 2024 ciro tanımları anlamca neredeyse aynı
skoru alıyor, embedding bunları ayıramıyor. Bu yüzden bölümdeki
"Geçerlilik: ..." satırından yıl aralığı çıkarılır ve parçaya etiket olarak
yazılır; arama yıla göre süzülür.
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

STRATEJILER = ("bolum", "cumle")


@dataclass
class Parca:
    id: int
    belge: str              # dosya adı, ör. is_kurallari.md
    bolum: str              # bölüm başlığı ("" = belgenin giriş kısmı)
    metin: str              # aranan metin (başlık önekiyle)
    govde: str              # önek olmadan, belgedeki ham metin
    gecerlilik_bas: int | None = None   # None = alt sınır yok
    gecerlilik_bit: int | None = None   # None = üst sınır yok
    ek: dict = field(default_factory=dict)

    def payload(self) -> dict:
        return {
            "belge": self.belge, "bolum": self.bolum, "metin": self.metin,
            "govde": self.govde, "gecerlilik_bas": self.gecerlilik_bas,
            "gecerlilik_bit": self.gecerlilik_bit,
        }


def gecerlilik(satir: str) -> tuple[int | None, int | None]:
    """'Geçerlilik: 2023 yılı' → (2023, 2023); '2024 ve sonraki yıllar' → (2024, None)."""
    yillar = [int(y) for y in re.findall(r"\b(19\d{2}|20\d{2})\b", satir)]
    if not yillar:
        return None, None
    bas, bit = min(yillar), max(yillar)
    if re.search(r"ve sonra|itibaren|sonraki", satir, re.I):
        bit = None
    elif re.search(r"ve önce|öncesi|kadar", satir, re.I):
        bas = None
    return bas, bit


def _bolumler(md: str) -> tuple[str, list[tuple[str, list[str]]]]:
    """(belge başlığı, [(bölüm başlığı, gövde satırları)]); ilk bölüm = giriş."""
    baslik = ""
    bolumler: list[tuple[str, list[str]]] = [("", [])]
    for satir in md.splitlines():
        s = satir.strip()
        if s.startswith("# ") and not baslik:
            baslik = s[2:].strip()
        elif s.startswith("## "):
            bolumler.append((s[3:].strip(), []))
        elif s:
            bolumler[-1][1].append(s)
    return baslik, [(b, g) for b, g in bolumler if g]


def parcala(md: str, belge: str, strateji: str = "bolum", baslangic_id: int = 0) -> list[Parca]:
    if strateji not in STRATEJILER:
        raise ValueError(f"bilinmeyen strateji: {strateji} (seçenekler: {STRATEJILER})")
    belge_basligi, bolumler = _bolumler(md)
    parcalar: list[Parca] = []
    for bolum, satirlar in bolumler:
        # Başlıksız giriş ("Bu belge … açıklar") kural taşımaz, yalnız yönlendirir.
        # ÖLÇÜLDÜ (R4 denemesi, 2026-12-17): "ciro tanımı" aramasında iki belgenin
        # girişi 3. ve 4. sıraya yerleşti, KDV kuralı 6.'ya itildi; k=4 ile ajan
        # KDV'yi görmedi ve ciroyu KDV dahil verdi. R3 ölçümü girişlerle yapılmıştı.
        if not bolum:
            continue
        bas = bit = None
        for s in satirlar:
            if s.lower().startswith("geçerlilik:"):
                bas, bit = gecerlilik(s)
        onek = f"{belge_basligi} > {bolum}" if bolum else belge_basligi
        if strateji == "bolum":
            gruplar = [satirlar]
        else:
            # "Geçerlilik:" satırı tek başına anlamsız; etiket olarak zaten taşınıyor.
            gruplar = [[s] for s in satirlar if not s.lower().startswith("geçerlilik:")]
        for g in gruplar:
            govde = "\n".join(g)
            parcalar.append(Parca(
                id=baslangic_id + len(parcalar), belge=belge, bolum=bolum,
                metin=f"{onek}\n{govde}", govde=govde,
                gecerlilik_bas=bas, gecerlilik_bit=bit,
            ))
    return parcalar


def klasoru_parcala(klasor: Path, strateji: str = "bolum") -> list[Parca]:
    """Klasördeki tüm .md belgeleri; id'ler klasör genelinde benzersiz."""
    tum: list[Parca] = []
    for yol in sorted(Path(klasor).glob("*.md")):
        tum += parcala(yol.read_text(encoding="utf-8"), yol.name, strateji, len(tum))
    return tum
