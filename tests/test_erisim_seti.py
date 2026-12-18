"""Altın erişim setinin (evals/erisim_seti.yaml) kendi testi.

Cevap anahtarı yanlışsa kütüphaneci doğru sayfayı getirse bile "yanlış"
sayılır — sınav haksız olur (bkz. eval'deki görünmez tire vakası).
Model / embedding çağrısı YOK; sadece metin kontrolü.

Doğrulananlar:
  · her altın cümle, belirtilen belgede BİREBİR ve TEK kez geçiyor
  · alanlar tutarlı (tür ↔ altın sayısı, yıl değerleri, benzersiz id)
  · belgelerde ve sette görünmez / kıvrık karakter yok
  · ciro tanımı bölümlerinde "Geçerlilik:" satırı var (R0 bulgusu)
"""

import math
from pathlib import Path

import yaml

KOK = Path(__file__).resolve().parent.parent
BELGE_DIR = KOK / "backend" / "ingest" / "ornek_belgeler"
SET_YOLU = KOK / "evals" / "erisim_seti.yaml"

TURLER = {"kolay", "esanlamli", "yil", "coklu", "cevapsiz"}
# Eşleşmeyi sessizce bozan karakterler: bölünmez tire, bölünmez/dar boşluk,
# kıvrık tırnaklar, sıfır genişlikli boşluk.
SINSI = {
    "‑": "bölünmez tire", " ": "bölünmez boşluk", " ": "dar boşluk",
    "‘": "kıvrık tek tırnak", "’": "kıvrık kesme", "“": "kıvrık çift tırnak",
    "”": "kıvrık çift tırnak", "​": "sıfır genişlikli boşluk",
}

gecti = basarisiz = 0


def kontrol(baslik, kosul, detay=""):
    global gecti, basarisiz
    if kosul:
        gecti += 1
        print(f"  [OK ] {baslik}")
    else:
        basarisiz += 1
        print(f"  [X  ] {baslik}  {detay}")


belgeler = {p.name: p.read_text(encoding="utf-8") for p in sorted(BELGE_DIR.glob("*.md"))}
SET_METNI = SET_YOLU.read_text(encoding="utf-8")
kayitlar = yaml.safe_load(SET_METNI)


def test_belgeler():
    print("\n=== Belgeler ===")
    kontrol("iki belge var", set(belgeler) == {"veri_sozlugu.md", "is_kurallari.md"},
            str(list(belgeler)))
    for ad, metin in [*belgeler.items(), ("erisim_seti.yaml", SET_METNI)]:
        bulunan = {isim for k, isim in SINSI.items() if k in metin}
        kontrol(f"{ad}: sinsi karakter yok", not bulunan, str(bulunan))
    kural = belgeler["is_kurallari.md"]
    for baslik in ("## Ciro tanımı (2023)", "## Ciro tanımı (2024 ve sonrası)"):
        bolum = kural.split(baslik, 1)[-1].split("\n## ", 1)[0]
        kontrol(f"'{baslik[3:]}' bölümünde Geçerlilik satırı var",
                baslik in kural and "\nGeçerlilik:" in bolum)


def test_set_yapisi():
    print("\n=== Set yapısı ===")
    idler = [k["id"] for k in kayitlar]
    kontrol(f"{len(kayitlar)} kayıt, id'ler benzersiz", len(idler) == len(set(idler)))
    for k in kayitlar:
        tur, altin = k.get("tur"), k.get("altin")
        kontrol(f"{k['id']}: tür geçerli ({tur})", tur in TURLER)
        kontrol(f"{k['id']}: sorgu ve neden dolu", bool(k.get("sorgu")) and bool(k.get("neden")))
        if tur == "cevapsiz":
            kontrol(f"{k['id']}: cevapsız → altın boş", altin == [])
        else:
            kontrol(f"{k['id']}: altın en az 1 cümle", bool(altin))
        if tur == "coklu":
            kontrol(f"{k['id']}: çoklu → en az 2 cümle", len(altin) >= 2)
        if "yil" in k:
            kontrol(f"{k['id']}: yıl 2023 ya da 2024", k["yil"] in (2023, 2024))


def test_altin_cumleler_birebir():
    print("\n=== Altın cümleler belgede birebir ===")
    for k in kayitlar:
        for a in k["altin"]:
            belge, cumle = a["belge"], a["cumle"]
            metin = belgeler.get(belge, "")
            kontrol(f"{k['id']}: '{cumle[:45]}…' {belge}'de geçiyor", cumle in metin,
                    f"belge var mı: {belge in belgeler}")
            # Cümle başka yerde de geçiyorsa "doğru parça" belirsizleşir.
            toplam = sum(m.count(cumle) for m in belgeler.values())
            kontrol(f"{k['id']}: tüm belgelerde tek kez geçiyor", toplam == 1, f"{toplam} kez")


def test_bozuk_cumle_yakalaniyor():
    """Testin kendisi çalışıyor mu? Tek harfi değişmiş cümle bulunmamalı."""
    print("\n=== Kendi kendini sınama ===")
    dogru = "Şirket ciroyu KDV hariç raporlar."
    metin = belgeler["is_kurallari.md"]
    kontrol("doğru cümle bulunuyor", dogru in metin)
    bozuk = dogru.replace("ç", "c")
    kontrol("ç→c değişmiş cümle bulunmuyor", bozuk != dogru and bozuk not in metin)
    kontrol("bölünmez boşluklu cümle bulunmuyor", dogru.replace(" ", " ") not in metin)


def test_metrikler():
    """evals/erisim.py'daki puanlama — yanlış ölçerse yanlış ayar 'en iyi' görünür."""
    print("\n=== Erişim metrikleri ===")
    from evals.erisim import en_iyi_esik, kapsanan, sorgu_metrikleri

    altin = [{"belge": "a.md", "cumle": "Bir."}, {"belge": "a.md", "cumle": "İki."}]
    kontrol("kapsanan: doğru belge + cümle", kapsanan("Bir.\nİki.", "a.md", altin) == {0, 1})
    kontrol("kapsanan: başka belgede aynı cümle sayılmaz", kapsanan("Bir.", "b.md", altin) == set())

    # 2 altın cümle; sonuçlar: [ilgisiz, 0'ı içeren, ilgisiz, 1'i içeren, ilgisiz]
    m = sorgu_metrikleri([set(), {0}, set(), {1}, set()], n_altin=2, n_ilgili_parca=2)
    kontrol("recall@1 = 0", m["recall@1"] == 0.0)
    kontrol("recall@3 = 0,5", m["recall@3"] == 0.5)
    kontrol("recall@5 = 1 ve tam@5 = 1", m["recall@5"] == 1.0 and m["tam@5"] == 1.0)
    kontrol("MRR = 1/2 (ilk doğru 2. sırada)", m["mrr"] == 0.5)
    kontrol("P@3 = 1/3", abs(m["p@3"] - 1 / 3) < 1e-9)
    beklenen_ndcg = (1 / math.log2(3) + 1 / math.log2(5)) / (1 + 1 / math.log2(3))
    kontrol("nDCG@5 elle hesapla aynı", abs(m["ndcg@5"] - beklenen_ndcg) < 1e-9, str(m["ndcg@5"]))
    m = sorgu_metrikleri([{0, 1}], n_altin=2, n_ilgili_parca=1)
    kontrol("iki cümle tek parçada: her şey tam", m["recall@1"] == 1 and m["ndcg@5"] == 1)
    m = sorgu_metrikleri([], n_altin=1, n_ilgili_parca=1)
    kontrol("boş sonuç: sıfır, çökme yok", m["recall@5"] == 0 and m["mrr"] == 0)

    dogruluk, esik = en_iyi_esik([0.8, 0.7, 0.6], [0.5, 0.4])
    kontrol("eşik: tam ayrılabilir → %100", dogruluk == 1.0 and 0.5 < esik <= 0.6, f"{dogruluk} {esik}")
    dogruluk, _ = en_iyi_esik([0.8, 0.5], [0.6])
    kontrol("eşik: iç içe geçmiş → %100'den az", dogruluk < 1.0)


test_belgeler()
test_set_yapisi()
test_metrikler()
test_altin_cumleler_birebir()
test_bozuk_cumle_yakalaniyor()
print(f"\n{'=' * 62}\nGECTI: {gecti}   BASARISIZ: {basarisiz}")
