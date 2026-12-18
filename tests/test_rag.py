"""RAG altyapısının testi (backend/rag) — gerçek model YOK, ağ YOK.

Anlam modeli yerine SahteGomucu (kelime torbası → sabit boyutlu vektör)
kullanılır; Qdrant gerçek (gömülü mod, geçici klasör). Doğrulananlar:
  · parçalama: bölüm/cümle stratejisi, geçerlilik yılları
  · her altın cümle (evals/erisim_seti.yaml) her stratejide TEK parçaya düşüyor
  · Türkçe kelimeleme: İ/I, önek kesme, durak kelimeler
  · Qdrant: kurma, dense/bm25/hibrit arama, yıl filtresi, yeniden açma
"""

import math
import shutil
import tempfile
import zlib
from pathlib import Path

import yaml

from backend import config
from backend.rag import bm25
from backend.rag.parcala import gecerlilik, klasoru_parcala, parcala

gecti = basarisiz = 0


def kontrol(baslik, kosul, detay=""):
    global gecti, basarisiz
    if kosul:
        gecti += 1
        print(f"  [OK ] {baslik}")
    else:
        basarisiz += 1
        print(f"  [X  ] {baslik}  {detay}")


class SahteGomucu:
    """Kelime torbası → 64 boyut. Ortak kelimesi çok olan metinler yakın düşer."""
    ad = "sahte"
    boyut = 64
    token = 0

    def _v(self, metin):
        v = [0.0] * self.boyut
        for k in bm25.kelimeler(metin, 4):
            v[zlib.crc32(k.encode()) % self.boyut] += 1.0
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / n for x in v]

    def belgeler(self, metinler):
        return [self._v(m) for m in metinler]

    def sorgu(self, metin):
        return self._v(metin)


ALTIN = [a for k in yaml.safe_load((config.BASE_DIR / "evals" / "erisim_seti.yaml")
                                   .read_text(encoding="utf-8")) for a in k["altin"]]


def test_gecerlilik():
    print("\n=== Geçerlilik satırı ===")
    kontrol("tek yıl", gecerlilik("Geçerlilik: 2023 yılı siparişleri.") == (2023, 2023))
    kontrol("açık uçlu", gecerlilik("Geçerlilik: 2024 ve sonraki yılların siparişleri.") == (2024, None))
    kontrol("aralık", gecerlilik("Geçerlilik: 2021-2023") == (2021, 2023))
    kontrol("yıl yok", gecerlilik("Geçerlilik: her zaman") == (None, None))


def test_parcalama():
    print("\n=== Parçalama ===")
    md = "# Başlık\nGiriş cümlesi.\n\n## A (2023)\nGeçerlilik: 2023 yılı.\nBir.\nİki.\n\n## B\nÜç.\n"
    b = parcala(md, "x.md", "bolum")
    kontrol("bölüm: giriş atlanır, 2 bölüm = 2 parça", len(b) == 2 and all(p.bolum for p in b),
            str([p.bolum for p in b]))
    kontrol("başlık öneki eklendi", b[0].metin.startswith("Başlık > A (2023)\n"))
    kontrol("bölüme geçerlilik yazıldı", (b[0].gecerlilik_bas, b[0].gecerlilik_bit) == (2023, 2023))
    kontrol("geçerliliksiz bölüm → None", b[1].gecerlilik_bas is None and b[1].gecerlilik_bit is None)
    c = parcala(md, "x.md", "cumle")
    kontrol("cümle: Geçerlilik satırı ayrı parça değil", len(c) == 3 and
            not any(p.govde.startswith("Geçerlilik") for p in c), str([p.govde for p in c]))
    kontrol("cümle parçası da geçerliliği taşır",
            [p.gecerlilik_bas for p in c if p.bolum == "A (2023)"] == [2023, 2023])

    for strateji in ("bolum", "cumle"):
        parcalar = klasoru_parcala(config.ORNEK_BELGE_DIR, strateji)
        kontrol(f"{strateji}: id'ler benzersiz ve sıralı",
                [p.id for p in parcalar] == list(range(len(parcalar))))
        tek = all(sum(a["cumle"] in p.govde and p.belge == a["belge"] for p in parcalar) == 1
                  for a in ALTIN)
        kontrol(f"{strateji}: her altın cümle tam olarak bir parçada ({len(parcalar)} parça)", tek)
        c23 = [p for p in parcalar if p.bolum == "Ciro tanımı (2023)"]
        c24 = [p for p in parcalar if p.bolum == "Ciro tanımı (2024 ve sonrası)"]
        kontrol(f"{strateji}: ciro 2023 → (2023, 2023)",
                c23 and all((p.gecerlilik_bas, p.gecerlilik_bit) == (2023, 2023) for p in c23))
        kontrol(f"{strateji}: ciro 2024 → (2024, None)",
                c24 and all((p.gecerlilik_bas, p.gecerlilik_bit) == (2024, None) for p in c24))


def test_kelimeleme():
    print("\n=== Türkçe kelimeleme ===")
    kontrol("İ → i, I → ı", bm25.kelimeler("İADE IĞDIR", None) == ["iade", "ığdır"])
    kontrol("önek 4: ciroya/cirosuna/ciro aynı",
            len({*bm25.kelimeler("ciro ciroya cirosuna", 4)}) == 1)
    kontrol("önek 5: ciroya ≠ cirosuna",
            bm25.kelimeler("ciroya cirosuna", 5) == ["ciroy", "ciros"])
    kontrol("durak kelimeler atılır, 'dahil/hariç' kalır",
            bm25.kelimeler("KDV dahil mi ve hariç mi", None) == ["kdv", "dahil", "hariç"])
    kontrol("sayı kalır", "2024" in bm25.kelimeler("2024 yılı", 4))
    i1, _ = bm25.sorgu_vektoru("KDV hariç")
    i2, _ = bm25.sorgu_vektoru("hariç KDV")
    kontrol("indeksler sabit ve sırasız eşit", i1 == i2 and len(i1) == 2)
    idx, val = bm25.belge_vektoru("kdv kdv kdv hariç", ort_uzunluk=4)
    kontrol("TF doygun: 3 tekrar < 3 × tek", max(val) < 3 * min(val) and len(idx) == 2)


def test_depo():
    print("\n=== Qdrant deposu ===")
    try:
        import qdrant_client  # noqa: F401
    except ImportError:
        print("  [ATLA] qdrant-client kurulu değil (backend/requirements-rag.txt)")
        return
    from backend.rag.depo import Depo, koleksiyon_adi

    klasor = Path(tempfile.mkdtemp(prefix="rag_test_"))
    g = SahteGomucu()
    try:
        depo = Depo(path=klasor)
        parcalar = klasoru_parcala(config.ORNEK_BELGE_DIR, "bolum")
        ad = koleksiyon_adi(g.ad, "bolum", 4)
        kontrol("koleksiyon adı", ad == "belgeler__sahte__bolum__o4")
        depo.kur(ad, parcalar, g, onek=4)
        kontrol("tüm parçalar yazıldı",
                depo.istemci.count(ad).count == len(parcalar))

        s = depo.ara(ad, "KDV hariç", yontem="bm25", k=3)
        kontrol("bm25: 'KDV hariç' → ilk sonuç KDV bölümü", s and s[0].bolum == "KDV",
                str([x.bolum for x in s]))
        s = depo.ara(ad, "satış temsilcisi primi", g, yontem="dense", k=3)
        kontrol("dense: prim sorgusu → Satış primi", s and s[0].bolum == "Satış primi",
                str([x.bolum for x in s]))
        s = depo.ara(ad, "büyük sipariş tutarı", g, yontem="hibrit", k=5)
        kontrol("hibrit: sonuç döner, k'yı aşmaz", 0 < len(s) <= 5)
        kontrol("hibrit: Büyük sipariş ilk 3'te", "Büyük sipariş" in [x.bolum for x in s[:3]],
                str([x.bolum for x in s]))

        def bolumler(yil):
            return {x.bolum for x in depo.ara(ad, "ciro tanımı", g, k=50, yontem="dense", yil=yil)}
        b23, b25, bhep = bolumler(2023), bolumler(2025), bolumler(None)
        kontrol("yıl 2023: 2024 tanımı elenir, 2023 kalır",
                "Ciro tanımı (2024 ve sonrası)" not in b23 and "Ciro tanımı (2023)" in b23)
        kontrol("yıl 2025: 2023 tanımı elenir, açık uçlu 2024 kalır",
                "Ciro tanımı (2023)" not in b25 and "Ciro tanımı (2024 ve sonrası)" in b25)
        kontrol("yıl filtresi etiketsiz bölümleri elemez", "KDV" in b23 and "KDV" in b25)
        # Bölüm ADI değil parça SAYISI.
        hepsi = depo.ara(ad, "ciro tanımı", g, k=50, yontem="dense")
        kontrol("yıl yok: hepsi gelir", len(hepsi) == len(parcalar) and len(bhep) <= len(parcalar),
                f"{len(hepsi)} / {len(parcalar)}")

        kontrol("sadece durak kelimeli sorgu: bm25 boş döner",
                depo.ara(ad, "ve mi ne", yontem="bm25") == [])
        kontrol("sadece durak kelimeli sorgu: hibrit dense'e düşer",
                len(depo.ara(ad, "ve mi ne", g, yontem="hibrit", k=2)) == 2)

        depo.kapat()
        depo = Depo(path=klasor)
        s = depo.ara(ad, "KDV hariç", yontem="bm25", k=1)
        kontrol("yeniden açınca önek ayarı etiketten okunur",
                depo._onek.get(ad) == 4 and s and s[0].bolum == "KDV")
        depo.kapat()
    finally:
        shutil.rmtree(klasor, ignore_errors=True)


test_gecerlilik()
test_parcalama()
test_kelimeleme()
test_depo()
print(f"\n{'=' * 62}\nGECTI: {gecti}   BASARISIZ: {basarisiz}")
