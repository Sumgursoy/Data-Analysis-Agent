"""Bilgi bankası: agent'ın `search_docs` aracının arkasındaki servis.

Belge klasörünü (config.RAG_BELGE_DIR) parçalar, Qdrant'a yazar ve arar.
Uygulama boyunca TEK örnek yaşar (gömülü Qdrant aynı klasörü iki kez
açamaz; model de bir kez yüklensin).

Pahalı işler bir kez yapılır:
  · Model ilk aramada yüklenir (bge-m3 CPU'da ~11 sn).
  · Dizin, belgelerin içeriği + parçalama kodu + ayarlardan çıkan bir PARMAK İZİYLE
    adlandırılır. Belgeler/ayarlar değişmediyse yeniden kodlanmaz; açılışta
    hazır dizin kullanılır. Değiştiyse yenisi kurulur, eskisi silinir.

Önceden ısıtmak için (ilk soruda bekletmesin):
    python -m backend.rag.servis "ciro nasıl hesaplanır"
"""

from __future__ import annotations

import hashlib
import importlib.util
import logging
import threading
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

from backend import config
from backend.rag.depo import Depo, Sonuc, koleksiyon_adi
from backend.rag.gomme import Gomucu, gomucu_kur
from backend.rag import bm25 as bm25_mod
from backend.rag import parcala as parcala_mod
from backend.rag.parcala import klasoru_parcala

log = logging.getLogger(__name__)

# Gömücü başına gereken paket (yoksa araç gizlenir, uygulama çalışmaya devam eder).
_PAKETLER = {"bge-m3": ["qdrant_client", "sentence_transformers"],
             "openai-small": ["qdrant_client", "openai"]}


def belgeler(klasor: Path) -> list[Path]:
    return sorted(klasor.glob("*.md")) if klasor.is_dir() else []


def hazir_mi() -> tuple[bool, str]:
    """search_docs gösterilebilir mi? (evet/hayır, neden)."""
    if not config.RAG_ACIK:
        return False, "RAG_ACIK=0"
    if not belgeler(config.RAG_BELGE_DIR):
        return False, f"belge yok: {config.RAG_BELGE_DIR}"
    eksik = [p for p in _PAKETLER.get(config.RAG_GOMUCU, ["qdrant_client"])
             if importlib.util.find_spec(p) is None]
    if eksik:
        return False, ("paket eksik: " + ", ".join(eksik)
                       + " (python -m pip install -r backend/requirements-rag.txt)")
    return True, ""


@dataclass
class Ayar:
    belge_dir: Path
    strateji: str = "bolum"
    yontem: str = "hibrit"
    onek: int | None = 5

    @classmethod
    def configten(cls) -> "Ayar":
        return cls(config.RAG_BELGE_DIR, config.RAG_STRATEJI,
                   config.RAG_YONTEM, config.RAG_ONEK)


class BilgiBankasi:
    def __init__(self, depo: Depo, gomucu_yap: Callable[[], Gomucu], ayar: Ayar):
        self.depo = depo
        self._gomucu_yap = gomucu_yap
        self.gomucu: Gomucu | None = None
        self.ayar = ayar
        self.koleksiyon: str | None = None
        self._kilit = threading.Lock()

    def _parmak_izi(self, gomucu_ad: str) -> str:
        h = hashlib.sha256()
        for yol in belgeler(self.ayar.belge_dir):
            h.update(yol.name.encode())
            h.update(yol.read_bytes())
        # Parçalama/kelimeleme kodu değişirse de dizin yeniden kurulmalı
        # (ör. giriş bölümlerinin atlanması belgeler aynıyken parçaları değiştirdi).
        for mod in (parcala_mod, bm25_mod):
            h.update(Path(mod.__file__).read_bytes())
        h.update(f"{gomucu_ad}|{self.ayar.strateji}|{self.ayar.onek}".encode())
        return h.hexdigest()[:10]

    def _hazirla(self) -> None:
        """Kilit altında çağrılır: model + güncel dizin hazır olsun."""
        if self.gomucu is None:
            self.gomucu = self._gomucu_yap()
        taban = koleksiyon_adi(self.gomucu.ad, self.ayar.strateji, self.ayar.onek)
        ad = f"{taban}__{self._parmak_izi(self.gomucu.ad)}"
        if ad == self.koleksiyon:
            return
        istemci = self.depo.istemci
        if not istemci.collection_exists(ad):
            parcalar = klasoru_parcala(self.ayar.belge_dir, self.ayar.strateji)
            log.info("RAG dizini kuruluyor: %s (%d parça)", ad, len(parcalar))
            self.depo.kur(ad, parcalar, self.gomucu, onek=self.ayar.onek)
        # Aynı ayarın eski (belgeler değişmeden önceki) dizinleri yer kaplamasın.
        for k in istemci.get_collections().collections:
            if k.name.startswith(taban + "__") and k.name != ad:
                istemci.delete_collection(k.name)
        self.koleksiyon = ad

    def ara(self, sorgu: str, k: int = 4, yil: int | None = None) -> list[Sonuc]:
        with self._kilit:
            self._hazirla()
            return self.depo.ara(self.koleksiyon, sorgu, self.gomucu, k=k,
                                 yontem=self.ayar.yontem, yil=yil)

    def kapat(self) -> None:
        self.depo.kapat()


_banka: BilgiBankasi | None = None
_banka_kilidi = threading.Lock()


def banka() -> BilgiBankasi:
    """Uygulamanın tek bilgi bankası (ilk çağrıda açılır)."""
    global _banka
    with _banka_kilidi:
        if _banka is None:
            depo = Depo(path=config.QDRANT_PATH, url=config.QDRANT_URL)
            _banka = BilgiBankasi(depo, lambda: gomucu_kur(config.RAG_GOMUCU),
                                  Ayar.configten())
        return _banka


def ayarla(yeni: BilgiBankasi | None) -> None:
    """Testler için: tek örneği değiştir (None → sıfırla)."""
    global _banka
    with _banka_kilidi:
        _banka = yeni


def _gecerlilik_metni(s: Sonuc) -> str:
    if s.gecerlilik_bas is None and s.gecerlilik_bit is None:
        return ""
    bas = s.gecerlilik_bas or ""
    bit = s.gecerlilik_bit or ""
    return f" · geçerlilik: {bas}–{bit}" if bas != bit else f" · geçerlilik: {bas}"


def bicimle(sonuclar: list[Sonuc], sorgu: str, yil: int | None) -> str:
    """Agent'ın okuyacağı metin. Skor YAZILMAZ: R3'te skorun cevapsız soruyu
    ayırmadığı ölçüldü; model sayıya değil metne bakarak karar versin."""
    filtre = f" · yıl filtresi: {yil}" if yil else ""
    if not sonuclar:
        return f"'{sorgu}' için belgelerde parça bulunamadı{filtre}."
    satirlar = [f"{len(sonuclar)} parça (alakalıdan aza doğru){filtre}. "
                "Parçalar soruyu cevaplamıyorsa belgede bu konuda kural yok demektir.\n"]
    for i, s in enumerate(sonuclar, 1):
        satirlar.append(f"[{i}] {s.belge} › {s.bolum}{_gecerlilik_metni(s)}\n{s.govde.strip()}\n")
    return "\n".join(satirlar).rstrip()


if __name__ == "__main__":
    import sys
    import time

    logging.basicConfig(level=logging.INFO)
    hazir, neden = hazir_mi()
    if not hazir:
        sys.exit(f"RAG hazır değil: {neden}")
    t = time.perf_counter()
    sorgu = " ".join(sys.argv[1:]) or "ciro nasıl hesaplanır"
    print(bicimle(banka().ara(sorgu, k=config.RAG_K), sorgu, None))
    print(f"\n({time.perf_counter() - t:.1f} sn, model yükleme + dizin dahil)")
