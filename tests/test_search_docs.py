"""search_docs aracının testi (R4) — gerçek model YOK, ağ YOK.

Anlam modeli yerine SahteGomucu; Qdrant gerçek (gömülü, geçici klasör).
Doğrulananlar:
  · araç yalnız RAG hazırsa modele gösterilir; prompt bölümü de aynı kararla gelir
  · handler: kaynaklı parça döner, yıl filtresi, k sınırı, hatalı argüman
  · dizin parmak izi: belgeler değişmeden yeniden kodlanmaz; değişince
    yenisi kurulur, eskisi silinir
"""

import asyncio
import math
import shutil
import tempfile
import zlib
from pathlib import Path

from backend import config
from backend.agent import prompts, tools
from backend.agent.session import AgentSession
from backend.rag import bm25, servis
from backend.rag.depo import Depo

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
    """Kelime torbası → 64 boyut. Kaç kez belge kodladığını sayar."""
    ad = "sahte"
    boyut = 64
    token = 0

    def __init__(self):
        self.belge_cagrisi = 0

    def _v(self, metin):
        v = [0.0] * self.boyut
        for k in bm25.kelimeler(metin, 4):
            v[zlib.crc32(k.encode()) % self.boyut] += 1.0
        n = math.sqrt(sum(x * x for x in v)) or 1.0
        return [x / n for x in v]

    def belgeler(self, metinler):
        self.belge_cagrisi += 1
        return [self._v(m) for m in metinler]

    def sorgu(self, metin):
        return self._v(metin)


def araclar_adlari():
    return [t["function"]["name"] for t in tools.aktif_araclar()]


def test_gorunurluk():
    print("\n── araç görünürlüğü ──")
    eski = config.RAG_ACIK
    try:
        config.RAG_ACIK = False
        kontrol("RAG_ACIK=0 → hazır değil", servis.hazir_mi() == (False, "RAG_ACIK=0"))
        kontrol("RAG_ACIK=0 → search_docs listede yok", "search_docs" not in araclar_adlari())
        kontrol("diğer 7 araç duruyor", len(araclar_adlari()) == 7, araclar_adlari())

        config.RAG_ACIK = True
        kontrol("RAG_ACIK=1 + paketler + belgeler → hazır", servis.hazir_mi()[0],
                servis.hazir_mi()[1])
        kontrol("RAG_ACIK=1 → search_docs listede", "search_docs" in araclar_adlari())

        eski_dir = config.RAG_BELGE_DIR
        bos = Path(tempfile.mkdtemp(prefix="rag_bos_"))
        config.RAG_BELGE_DIR = bos
        kontrol("belge yoksa gizlenir", not servis.hazir_mi()[0] and
                "search_docs" not in araclar_adlari())
        config.RAG_BELGE_DIR = eski_dir
        shutil.rmtree(bos, ignore_errors=True)
    finally:
        config.RAG_ACIK = eski

    kontrol("prompt: belgesizken belge bölümü yok",
            "search_docs" not in prompts.build_system_prompt("(katalog)"))
    p = prompts.build_system_prompt("(katalog)", belgeler=True)
    kontrol("prompt: belgeliyken bölüm var, katalogdan önce",
            0 < p.index("search_docs") < p.index("# Mevcut veri"))


def calistir(oturum, **args):
    return asyncio.run(tools.dispatch(oturum, "search_docs", args))


def test_handler():
    print("\n── handler ──")
    gecici = Path(tempfile.mkdtemp(prefix="rag_arac_"))
    eski = (config.RAG_ACIK, config.SESSIONS_DIR)
    depo = None
    try:
        config.RAG_ACIK = True
        config.SESSIONS_DIR = gecici / "sessions"
        depo = Depo(path=gecici / "qdrant")
        g = SahteGomucu()
        servis.ayarla(servis.BilgiBankasi(
            depo, lambda: g, servis.Ayar(config.ORNEK_BELGE_DIR, "bolum", "hibrit", 5)))
        oturum = AgentSession("rag-test")

        s = calistir(oturum, query="Kurumsal kanal KDV hariç mi girilir?")
        kontrol("başarılı döner", s.ok, s.text[:200])
        kontrol("kaynak 'belge › bölüm' biçiminde", "is_kurallari.md › KDV" in s.text, s.text[:300])
        kontrol("ham metin geliyor (1,20'ye bölme kuralı)", "1,20" in s.text)
        kontrol("skor yazılmıyor", "skor" not in s.text.lower())
        kontrol("varsayılan k parça", s.text.count(" › ") == config.RAG_K, s.text.count(" › "))

        s23 = calistir(oturum, query="ciro tanımı", yil=2023, k=8)
        kontrol("yil=2023: 2024 tanımı gelmez",
                "Ciro tanımı (2024 ve sonrası)" not in s23.text and "Ciro tanımı (2023)" in s23.text)
        kontrol("yıl filtresi çıktıda belirtilir", "yıl filtresi: 2023" in s23.text)
        kontrol("geçerlilik etiketi gösterilir", "geçerlilik: 2023" in s23.text, s23.text[:400])

        s24 = calistir(oturum, query="ciro tanımı", yil="2024", k=8)
        kontrol("yil metin olarak gelse de çalışır, açık uçlu aralık '2024–'",
                s24.ok and "geçerlilik: 2024–" in s24.text)

        cok = calistir(oturum, query="ciro", k=50)
        kontrol("k en çok 8", cok.ok and cok.text.count(" › ") == 8, cok.text.count(" › "))

        bos = calistir(oturum, query="   ")
        kontrol("boş sorgu → EmptyQuery", not bos.ok and bos.error_type == "EmptyQuery")
        kotu = calistir(oturum, query="ciro", yil="geçen yıl")
        kontrol("sayı olmayan yil → BadArguments", not kotu.ok and kotu.error_type == "BadArguments")

        izler = [k for k in oturum.read_trace() if k["type"] == "search_docs"]
        kontrol("trace'e yazılıyor (sorgu + bulunan bölümler)",
                izler and izler[0]["query"].startswith("Kurumsal") and izler[0]["sonuclar"])

        config.RAG_ACIK = False
        kapali = calistir(oturum, query="ciro")
        kontrol("RAG kapalıyken çağrılırsa RagKapali", not kapali.ok and
                kapali.error_type == "RagKapali")
    finally:
        config.RAG_ACIK, config.SESSIONS_DIR = eski
        servis.ayarla(None)
        if depo:
            depo.kapat()
        shutil.rmtree(gecici, ignore_errors=True)


def test_parmak_izi():
    print("\n── dizin parmak izi ──")
    gecici = Path(tempfile.mkdtemp(prefix="rag_iz_"))
    belgeler = gecici / "belgeler"
    shutil.copytree(config.ORNEK_BELGE_DIR, belgeler)
    depo = Depo(path=gecici / "qdrant")
    try:
        ayar = servis.Ayar(belgeler, "bolum", "hibrit", 5)
        g1 = SahteGomucu()
        b1 = servis.BilgiBankasi(depo, lambda: g1, ayar)
        b1.ara("ciro")
        b1.ara("KDV")
        kontrol("ilk aramada dizin kurulur, ikincide tekrar kurulmaz", g1.belge_cagrisi == 1)

        g2 = SahteGomucu()
        b2 = servis.BilgiBankasi(depo, lambda: g2, ayar)
        b2.ara("ciro")
        kontrol("yeniden açılışta belgeler değişmediyse yeniden kodlanmaz",
                g2.belge_cagrisi == 0 and b2.koleksiyon == b1.koleksiyon)

        yol = belgeler / "is_kurallari.md"
        yol.write_text(yol.read_text(encoding="utf-8") +
                       "\n## Kargo ücreti\n\nKargo ücreti ciroya dahil edilmez.\n",
                       encoding="utf-8")
        sonuc = b2.ara("kargo ücreti ciroya dahil mi", k=1)
        adlar = [k.name for k in depo.istemci.get_collections().collections]
        kontrol("belge değişince yeni dizin kurulur", g2.belge_cagrisi == 1 and
                b2.koleksiyon != b1.koleksiyon)
        kontrol("yeni bölüm bulunur", sonuc and sonuc[0].bolum == "Kargo ücreti",
                sonuc and sonuc[0].bolum)
        kontrol("eski dizin silinir", b1.koleksiyon not in adlar and len(adlar) == 1, adlar)
    finally:
        depo.kapat()
        shutil.rmtree(gecici, ignore_errors=True)


def test_bicim():
    print("\n── biçim ──")
    kontrol("sonuç yoksa açık mesaj",
            "bulunamadı" in servis.bicimle([], "kargo", None))


test_gorunurluk()
test_handler()
test_parmak_izi()
test_bicim()
print(f"\n{'=' * 62}\nGECTI: {gecti}   BASARISIZ: {basarisiz}")
