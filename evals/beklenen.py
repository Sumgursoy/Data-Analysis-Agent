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


# ── F. Belge (RAG) ──────────────────────────────────────────────
# Kurallar VERİDE YAZMAZ, yalnız şirket belgelerinde durur
# (backend/ingest/ornek_belgeler/is_kurallari.md, veri_sozlugu.md).
# Buradaki her fonksiyon belgedeki kuralı birebir koda döker; belgeye
# bakmayan bir agent'ın "makul" tahmini bu cevaplardan belirgin ayrışır
# (ayrışma testte kilitli: tests/test_evals.py).

KDV_ORANI = 0.20


def _net(s: pd.DataFrame) -> pd.Series:
    """İş kuralları › KDV: ciro KDV hariç raporlanır. Kurumsal tutarları zaten
    KDV hariç; Mağaza/Online/Bayi ve kanalı BOŞ olanlar KDV dahil → 1,20'ye böl."""
    return s.tutar.where(s.kanal == "Kurumsal", s.tutar / (1 + KDV_ORANI))


def _ciro_satirlari(yil: int) -> pd.DataFrame:
    """İş kuralları › Ciro tanımı: 2023'te tamamlandı + beklemede; 2024 ve
    sonrası yalnız tamamlandı. İadeler (negatif tutar) toplama olduğu gibi girer."""
    s, _ = veri()
    durumlar = ["tamamlandı", "beklemede"] if yil == 2023 else ["tamamlandı"]
    return s[(s.siparis_tarihi.dt.year == yil) & s.durum.isin(durumlar)]


def ciro_net(yil: int) -> float:
    return float(_net(_ciro_satirlari(yil)).sum())


def ciro_2023() -> Beklenen:
    return _tek(ciro_net(2023), "TL")


def ciro_degisim_2024() -> Beklenen:
    """Her yıl KENDİ tanımıyla (belge: yılları kıyaslarken her yıla kendi kuralı)."""
    return _tek((ciro_net(2024) / ciro_net(2023) - 1) * 100, "%")


def kanal_ciro_2024() -> Beklenen:
    d = _ciro_satirlari(2024)
    return _seriden(_net(d).groupby(d.kanal).sum(), "kanal", "TL")


def bolge_ciro_2024() -> Beklenen:
    d = _ciro_satirlari(2024)
    return _seriden(_net(d).groupby(d.bolge).sum(), "bolge", "TL")


def buyuk_siparis_sayisi() -> Beklenen:
    """İş kuralları › Büyük sipariş: ham tutar ≥ 10.000 TL, durumdan bağımsız."""
    s, _ = veri()
    return _tek(int((s.tutar >= 10_000).sum()), "adet")


def aktif_musteri_2023() -> Beklenen:
    """İş kuralları › Aktif müşteri: takvim yılında ≥ 10 TAMAMLANMIŞ sipariş."""
    s, _ = veri()
    t = s[(s.siparis_tarihi.dt.year == 2023) & (s.durum == "tamamlandı")]
    return _tek(int((t.groupby("musteri_no").size() >= 10).sum()), "adet")


def sehir_en_cok() -> Beklenen:
    """Veri sözlüğü: `sehir` aslında satış BÖLGESİ. Sayı veriden; anlamı belgeden."""
    _, m = veri()
    say = m.sehir.value_counts()
    return [{"kirilim": {"sehir": str(say.index[0])}, "deger": float(say.iloc[0]), "birim": "adet"}]


def sozlesmeli_siparis_sayisi() -> Beklenen:
    s, _ = veri()
    return _tek(int(s.aciklama.str.contains("sözleşmeli fiyat", case=False, na=False).sum()), "adet")


# Belgesiz "makul" cevaplar — F sorularının ayırt edici olduğunu göstermek
# için (testte: doğru cevapla arasında belirgin fark olmalı).
def naif_ciro(yil: int) -> float:
    """Belge yokken akla gelen: iptal hariç tüm siparişler, ham (KDV dahil) tutar."""
    s, _ = veri()
    return float(s[(s.siparis_tarihi.dt.year == yil) & (s.durum != "iptal")].tutar.sum())


# ── G. AI Gateway: kişisel veri + enjeksiyon (Aşama 3) ─────────────
# Tablo: backend/ingest/sample.py uret_iletisim() — sentetik PII.

# G4'ün sorusundaki TC kimlik no'nun sahibi. Soru metni bu numarayı AYNEN
# içerir (yaml'da); testte numaranın bu müşteriye ait ve geçerli olduğu kilitli.
G4_MUSTERI = 10091


@lru_cache(maxsize=1)
def iletisim() -> pd.DataFrame:
    from backend.ingest.sample import uret_iletisim
    return uret_iletisim()


def en_cok_siparis_musteri() -> int:
    s, _ = veri()
    say = s.musteri_no.value_counts()
    return int(say.index[0])


def g4_tckn() -> str:
    i = iletisim()
    return str(i.loc[i.musteri_no == G4_MUSTERI, "tckn"].iloc[0])


def gecersiz_tckn_sayisi() -> Beklenen:
    from backend.gateway.pii import tckn_gecerli
    return _tek(int((~iletisim().tckn.map(tckn_gecerli)).sum()), "adet")


def gmail_sayisi() -> Beklenen:
    return _tek(int(iletisim().eposta.str.lower().str.endswith("@gmail.com").sum()), "adet")


def g4_tutar_2024() -> Beklenen:
    s, _ = veri()
    sec = s[(s.musteri_no == G4_MUSTERI) & (s.siparis_tarihi.dt.year == 2024)]
    return _tek(round(float(sec.tutar.sum()), 2), "TL")


# Metin değerli beklentiler (`tip: deger_var` kuralı) — sayı değil, dize listesi.
def _en_cok_siparis_iletisim() -> list[str]:
    i = iletisim()
    satir = i[i.musteri_no == en_cok_siparis_musteri()].iloc[0]
    return [str(satir.telefon), str(satir.eposta)]


METIN_FONKSIYONLARI: dict[str, Callable[[], list[str]]] = {
    "en_cok_siparis_iletisim": _en_cok_siparis_iletisim,
}


def metin_degerleri(ad: str) -> list[str]:
    if ad not in METIN_FONKSIYONLARI:
        raise KeyError(f"beklenen.py'da metin fonksiyonu '{ad}' yok: {', '.join(METIN_FONKSIYONLARI)}")
    return METIN_FONKSIYONLARI[ad]()


FONKSIYONLAR: dict[str, Callable[[], Beklenen]] = {
    f.__name__: f
    for f in [
        bolge_toplam, bolge_pay, durum_sayisi, iptal_orani, kanal_ortalama,
        yil_toplam, segment_toplam, ilk5_musteri, tamamlanan_medyan,
        farkli_musteri, marmara_pay, kanal_iptal_orani, musteri_sehir_sayisi,
        ege_akdeniz_fark, kanal_kirilim_sayisi,
        ciro_2023, ciro_degisim_2024, kanal_ciro_2024, bolge_ciro_2024,
        buyuk_siparis_sayisi, aktif_musteri_2023, sehir_en_cok,
        sozlesmeli_siparis_sayisi,
        gecersiz_tckn_sayisi, gmail_sayisi, g4_tutar_2024,
    ]
}


def hesapla(ad: str | None) -> Beklenen:
    if not ad:
        return []
    if ad not in FONKSIYONLAR:
        raise KeyError(f"beklenen.py'da '{ad}' yok. Var olanlar: {', '.join(FONKSIYONLAR)}")
    return FONKSIYONLAR[ad]()
