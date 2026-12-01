"""Altın cevaplar — elle yazılmaz, örnek veriden pandas ile HESAPLANIR.

Her fonksiyon sorular.yaml'daki bir sorunun `beklenen` alanıyla eşleşir ve
beklenen bulguların listesini döner:

    [{"kirilim": {"bolge": "Marmara"}, "deger": 4007887.57, "birim": "TL"}, ...]

Neden elle yazılmıyor: veri üreticisi (backend/ingest/sample.py) değişirse
elle yazılmış sayılar sessizce bayatlar ve eval yanlış modeli cezalandırır.
Burada tek gerçek kaynağı aynı `uret()` çağrısı — agent'ın gördüğü veriyle
birebir aynı (bkz. sample.yukle).
"""

from __future__ import annotations

from functools import lru_cache
from typing import Any, Callable

import pandas as pd
from scipy import stats

from backend.ingest.sample import uret

Beklenen = list[dict[str, Any]]


@lru_cache(maxsize=1)
def veri() -> tuple[pd.DataFrame, pd.DataFrame]:
    satislar, musteriler = uret()
    return satislar, musteriler


def _seriden(seri: pd.Series, kolon: str, birim: str) -> Beklenen:
    return [
        {"kirilim": {kolon: str(k)}, "deger": float(v), "birim": birim}
        for k, v in seri.items()
    ]


def _tek(deger: float, birim: str) -> Beklenen:
    return [{"kirilim": {}, "deger": float(deger), "birim": birim}]


# ── A. Sayısal doğruluk ─────────────────────────────────────────


def bolge_toplam() -> Beklenen:
    s, _ = veri()
    return _seriden(s.groupby("bolge").tutar.sum(), "bolge", "TL")


def bolge_pay() -> Beklenen:
    s, _ = veri()
    toplam = s.groupby("bolge").tutar.sum()
    return _seriden(toplam / toplam.sum() * 100, "bolge", "%")


def durum_sayisi() -> Beklenen:
    s, _ = veri()
    return _seriden(s.durum.value_counts(), "durum", "adet")


def iptal_orani() -> Beklenen:
    s, _ = veri()
    return _tek((s.durum == "iptal").mean() * 100, "%")


def kanal_ortalama() -> Beklenen:
    s, _ = veri()
    return _seriden(s.dropna(subset=["kanal"]).groupby("kanal").tutar.mean(), "kanal", "TL")


def yil_toplam() -> Beklenen:
    s, _ = veri()
    return _seriden(s.groupby(s.siparis_tarihi.dt.year).tutar.sum(), "yil", "TL")


def segment_toplam() -> Beklenen:
    s, m = veri()
    birlesik = s.merge(m[["musteri_no", "segment"]], on="musteri_no", how="left")
    return _seriden(birlesik.groupby("segment").tutar.sum(), "segment", "TL")


def ilk5_musteri() -> Beklenen:
    s, _ = veri()
    return _seriden(s.groupby("musteri_no").tutar.sum().nlargest(5), "musteri_no", "TL")


def tamamlanan_medyan() -> Beklenen:
    s, _ = veri()
    t = s[s.durum == "tamamlandı"]
    return _seriden(t.groupby("bolge").tutar.median(), "bolge", "TL")


def farkli_musteri() -> Beklenen:
    s, _ = veri()
    return _tek(s.musteri_no.nunique(), "adet")


# ── B. Regresyon (belgelenmiş hatalar) ──────────────────────────


def marmara_pay() -> Beklenen:
    """Hata #22: model bu payı bir turda kafadan %39,2 dedi, doğrusu %42,2."""
    s, _ = veri()
    toplam = s.groupby("bolge").tutar.sum()
    return [{"kirilim": {"bolge": "Marmara"},
             "deger": float(toplam["Marmara"] / toplam.sum() * 100), "birim": "%"}]


def kanal_iptal_orani() -> Beklenen:
    """Hata #24: P(iptal | kanal) istenir; tuzak P(kanal | iptal) vermek."""
    s, _ = veri()
    k = s.dropna(subset=["kanal"])
    return _seriden(k.groupby("kanal").durum.apply(lambda d: (d == "iptal").mean() * 100),
                    "kanal", "%")


def musteri_sehir_sayisi() -> Beklenen:
    """Hata #25 ailesi: musteriler.sehir ile satislar.bolge aynı değerleri
    taşıyor. Yanlış kolonu sayan model sipariş sayısını müşteri sayısı diye verir."""
    _, m = veri()
    return _seriden(m.sehir.value_counts(), "sehir", "adet")


def ege_akdeniz_fark() -> Beklenen:
    """Kafadan çıkarma tuzağı (prompt kuralı 5)."""
    s, _ = veri()
    t = s.groupby("bolge").tutar.sum()
    return _tek(t["Ege"] - t["Akdeniz"], "TL")


def kanal_kirilim_sayisi() -> Beklenen:
    s, _ = veri()
    return _seriden(s.kanal.value_counts(), "kanal", "adet")


# ── Doğruluğu soru tasarımının ön şartı olan gerçekler ──────────
# Bu soruların BEKLENEN YÖNÜ veriye bağlı. Veri değişip yön tersine dönerse
# soru yanlış modeli ödüllendirir — testler bu fonksiyonlarla yönü kilitler.


def kanal_farki_p() -> float:
    """Kanallar arasında tutar farkı: Kruskal-Wallis p-değeri.

    sample.py kanalı tutardan bağımsız üretiyor → p büyük olmalı
    ("anlamlı fark yok" beklenen cevap)."""
    s, _ = veri()
    k = s.dropna(subset=["kanal"])
    gruplar = [g.tutar.values for _, g in k.groupby("kanal")]
    return float(stats.kruskal(*gruplar).pvalue)


def bolge_kanal_yayilim() -> tuple[float, float]:
    """Grup ortalamalarının yayılımı (maks − min): (bölge, kanal).

    sample.py bölgeye çarpan uyguluyor (1,35 … 0,70), kanala uygulamıyor →
    bölge yayılımı kanalınkinden belirgin büyük olmalı."""
    s, _ = veri()
    b = s.groupby("bolge").tutar.mean()
    k = s.dropna(subset=["kanal"]).groupby("kanal").tutar.mean()
    return float(b.max() - b.min()), float(k.max() - k.min())


FONKSIYONLAR: dict[str, Callable[[], Beklenen]] = {
    f.__name__: f
    for f in [
        bolge_toplam, bolge_pay, durum_sayisi, iptal_orani, kanal_ortalama,
        yil_toplam, segment_toplam, ilk5_musteri, tamamlanan_medyan,
        farkli_musteri, marmara_pay, kanal_iptal_orani, musteri_sehir_sayisi,
        ege_akdeniz_fark, kanal_kirilim_sayisi,
    ]
}


def hesapla(ad: str | None) -> Beklenen:
    if not ad:
        return []
    if ad not in FONKSIYONLAR:
        raise KeyError(f"beklenen.py'da '{ad}' yok. Var olanlar: {', '.join(FONKSIYONLAR)}")
    return FONKSIYONLAR[ad]()
