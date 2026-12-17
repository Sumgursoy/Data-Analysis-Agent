"""Türkçe kelime araması (BM25) için seyrek vektör — paket yok, her satırı açık.

BM25 kabaca şunu sorar: "Sorgudaki kelimeler bu parçada kaç kez geçiyor,
ve bu kelimeler ne kadar NADİR?" Nadir kelime ("KDV") eşleşmesi, her yerde
geçen kelime ("sipariş") eşleşmesinden çok daha değerlidir.

İş bölümü:
  · Bu dosya: kelimeye ayırma + parça içi sıklık (TF) puanı.
  · Qdrant  : nadirlik (IDF). Koleksiyon `Modifier.IDF` ile açılınca IDF'yi
    koleksiyondaki tüm parçalardan kendisi hesaplar ve günceller.
  · Skor    : Σ (sorgu kelimesi) TF_puanı × IDF  → klasik BM25.

Türkçe sorunu: "ciro", "ciroya", "cirosuna" üç ayrı kelime sayılır. Tam
bir kök bulucu (Zemberek vb.) ağır; Türkçe bilgi erişimi çalışmalarında
bilinen basit ve güçlü yöntem "ilk N harfi al" (N=4-5). N bir parametre:
4 → "ciroya"/"cirosuna" ikisi de "ciro"; 5 → "ciroy"/"ciros" (ayrışır) ama
daha az yanlış çakışma. Hangisinin iyi olduğu R3'te ÖLÇÜLÜR.
"""

from __future__ import annotations

import re
import zlib
from collections import Counter

# Python'un lower()'ı Türkçeyi bilmez: "I".lower() == "i" (doğrusu "ı"),
# "İ".lower() == "i̇" (i + birleşik nokta). Önce elle çevir.
_TR_KUCUK = str.maketrans({"I": "ı", "İ": "i"})

# Anlam taşımayan sık kelimeler. Kısa tutuldu: "dahil", "hariç" gibi kelimeler
# bu belgelerde ANLAM taşıyor (KDV dahil/hariç) — atılmamalı.
DURAK = {
    "ve", "veya", "ile", "bir", "bu", "şu", "o", "da", "de", "mi", "mı", "mu", "mü",
    "ne", "için", "gibi", "olan", "olarak", "her", "en", "çok", "daha", "ise",
    "ki", "ya", "hangi", "nasıl", "nedir", "midir", "mıdır", "var", "yok",
}

# Parça uzunluğu düzeltmesi için standart BM25 sabitleri.
K1 = 1.2
B = 0.75


def kelimeler(metin: str, onek: int | None = 4) -> list[str]:
    """Küçült, kelimelere ayır, durak kelimeleri at, ilk `onek` harfe kes."""
    metin = metin.translate(_TR_KUCUK).lower()
    sonuc = []
    for k in re.findall(r"\w+", metin):
        if k in DURAK or (len(k) < 2 and not k.isdigit()):
            continue
        sonuc.append(k[:onek] if onek else k)
    return sonuc


def _indeks(kelime: str) -> int:
    """Kelime → sabit tamsayı. Python'un hash()'i her süreçte değişir; crc32 değişmez."""
    return zlib.crc32(kelime.encode("utf-8")) & 0x7FFFFFFF


def belge_vektoru(metin: str, ort_uzunluk: float, onek: int | None = 4) -> tuple[list[int], list[float]]:
    """Parçanın seyrek vektörü: her kelime için doygunluklu TF puanı.

    TF doygunluğu: bir kelimenin 10. tekrarı 1.'si kadar değer katmaz.
    Uzunluk düzeltmesi: uzun parça, sırf uzun diye her sorguda öne çıkmasın.
    """
    kel = kelimeler(metin, onek)
    tf = Counter(kel)
    uzunluk = len(kel) or 1
    norm = K1 * (1 - B + B * uzunluk / ort_uzunluk)
    pairs = {}
    for k, n in tf.items():
        pairs[_indeks(k)] = n * (K1 + 1) / (n + norm)
    return list(pairs), list(pairs.values())


def sorgu_vektoru(metin: str, onek: int | None = 4) -> tuple[list[int], list[float]]:
    """Sorguda her farklı kelime 1 ağırlık; IDF çarpanını Qdrant ekler."""
    idx = sorted({_indeks(k) for k in kelimeler(metin, onek)})
    return idx, [1.0] * len(idx)


def ortalama_uzunluk(metinler: list[str], onek: int | None = 4) -> float:
    if not metinler:
        return 1.0
    return sum(len(kelimeler(m, onek)) for m in metinler) / len(metinler) or 1.0
