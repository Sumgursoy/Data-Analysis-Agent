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


test_belgeler()
test_set_yapisi()
test_altin_cumleler_birebir()
test_bozuk_cumle_yakalaniyor()
print(f"\n{'=' * 62}\nGECTI: {gecti}   BASARISIZ: {basarisiz}")
