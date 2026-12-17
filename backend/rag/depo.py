"""Qdrant deposu: parçaları yaz, ara.

Her parça Qdrant'ta tek nokta (point) olarak durur ve İKİ vektör taşır:
  "dense" : anlam vektörü (gomme.py)      → "ne demek istiyor?"
  "bm25"  : seyrek kelime vektörü (bm25.py) → "hangi kelimeler geçiyor?"
Yanında payload (etiketler): belge, bölüm, metin, geçerlilik yılları.

Arama yöntemleri (R3'te kıyaslanır):
  dense  : sadece anlam
  bm25   : sadece kelime
  hibrit : ikisini ayrı ayrı arar, sıralamaları RRF ile birleştirir.
           RRF (Reciprocal Rank Fusion): her listede 1. olana çok, 10. olana
           az puan; puanlar toplanır. Skorların ölçeği farklı (kosinüs ~0-1,
           BM25 sınırsız) olduğu için skor değil SIRA birleştirilir.

Yıl filtresi: yil verilirse geçerlilik aralığı o yılı kapsamayan parçalar
elenir; geçerlilik etiketi olmayan parçalar her yıl için geçerlidir.

Gömülü mod notu: aynı klasörü aynı anda tek bir QdrantClient açabilir
(dosya kilidi) — Depo nesnesini paylaş, iki tane açma.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from backend.rag import bm25
from backend.rag.gomme import Gomucu
from backend.rag.parcala import Parca

YONTEMLER = ("dense", "bm25", "hibrit")


@dataclass
class Sonuc:
    id: int
    skor: float
    belge: str
    bolum: str
    metin: str
    govde: str
    gecerlilik_bas: int | None
    gecerlilik_bit: int | None


class Depo:
    def __init__(self, path: Path | str | None = None, url: str | None = None):
        from qdrant_client import QdrantClient
        if url:
            self.istemci = QdrantClient(url=url)
        else:
            Path(path).mkdir(parents=True, exist_ok=True)
            self.istemci = QdrantClient(path=str(path))
        # Koleksiyon başına BM25 ayarı (önek) — sorgu da AYNI şekilde kelimelenmeli.
        self._onek: dict[str, int | None] = {}

    def kapat(self):
        self.istemci.close()

    # ── yazma ───────────────────────────────────────────────────────
    def kur(self, koleksiyon: str, parcalar: list[Parca], gomucu: Gomucu,
            onek: int | None = 4) -> None:
        """Koleksiyonu SIFIRDAN kurar (varsa silinir) ve parçaları yazar."""
        from qdrant_client import models

        if self.istemci.collection_exists(koleksiyon):
            self.istemci.delete_collection(koleksiyon)
        self.istemci.create_collection(
            koleksiyon,
            vectors_config={"dense": models.VectorParams(
                size=gomucu.boyut, distance=models.Distance.COSINE)},
            # IDF'yi Qdrant hesaplar (bkz. bm25.py başı).
            sparse_vectors_config={"bm25": models.SparseVectorParams(
                modifier=models.Modifier.IDF)},
        )
        metinler = [p.metin for p in parcalar]
        dense = gomucu.belgeler(metinler)
        ort = bm25.ortalama_uzunluk(metinler, onek)
        noktalar = []
        for p, d in zip(parcalar, dense):
            idx, val = bm25.belge_vektoru(p.metin, ort, onek)
            noktalar.append(models.PointStruct(
                id=p.id,
                vector={"dense": d, "bm25": models.SparseVector(indices=idx, values=val)},
                payload={**p.payload(), "bm25_onek": onek},
            ))
        self.istemci.upsert(koleksiyon, noktalar)
        self._onek[koleksiyon] = onek

    # ── okuma ───────────────────────────────────────────────────────
    def _onek_bul(self, koleksiyon: str) -> int | None:
        if koleksiyon not in self._onek:
            # Depo yeniden açıldıysa ayarı parçadaki etiketten geri oku.
            nokta, _ = self.istemci.scroll(koleksiyon, limit=1, with_payload=True)
            self._onek[koleksiyon] = nokta[0].payload.get("bm25_onek") if nokta else 4
        return self._onek[koleksiyon]

    @staticmethod
    def _yil_filtresi(yil: int | None):
        if yil is None:
            return None
        from qdrant_client import models

        def kapsar(alan: str, aralik: models.Range):
            return models.Filter(should=[
                models.IsEmptyCondition(is_empty=models.PayloadField(key=alan)),
                models.FieldCondition(key=alan, range=aralik),
            ])
        return models.Filter(must=[
            kapsar("gecerlilik_bas", models.Range(lte=yil)),
            kapsar("gecerlilik_bit", models.Range(gte=yil)),
        ])

    def ara(self, koleksiyon: str, sorgu: str, gomucu: Gomucu | None = None,
            k: int = 5, yontem: str = "hibrit", yil: int | None = None,
            aday: int = 20) -> list[Sonuc]:
        """En alakalı k parça. `aday`: hibritte her listeden alınan aday sayısı."""
        from qdrant_client import models

        if yontem not in YONTEMLER:
            raise ValueError(f"bilinmeyen yöntem: {yontem} (seçenekler: {YONTEMLER})")
        filtre = self._yil_filtresi(yil)

        sp_idx, sp_val = bm25.sorgu_vektoru(sorgu, self._onek_bul(koleksiyon))
        seyrek = models.SparseVector(indices=sp_idx, values=sp_val)
        if yontem != "bm25":
            if gomucu is None:
                raise ValueError(f"'{yontem}' araması için gomucu gerekli")
            yogun = gomucu.sorgu(sorgu)

        # Sorguda hiç anlamlı kelime yoksa (hepsi durak kelime) BM25 boş döner.
        if yontem == "bm25" and not sp_idx:
            return []
        if yontem == "hibrit" and not sp_idx:
            yontem = "dense"

        if yontem == "dense":
            cevap = self.istemci.query_points(
                koleksiyon, query=yogun, using="dense", limit=k,
                query_filter=filtre, with_payload=True)
        elif yontem == "bm25":
            cevap = self.istemci.query_points(
                koleksiyon, query=seyrek, using="bm25", limit=k,
                query_filter=filtre, with_payload=True)
        else:
            cevap = self.istemci.query_points(
                koleksiyon,
                prefetch=[
                    models.Prefetch(query=yogun, using="dense", limit=aday, filter=filtre),
                    models.Prefetch(query=seyrek, using="bm25", limit=aday, filter=filtre),
                ],
                query=models.FusionQuery(fusion=models.Fusion.RRF),
                limit=k, with_payload=True)

        return [
            Sonuc(id=n.id, skor=n.score, belge=n.payload["belge"], bolum=n.payload["bolum"],
                  metin=n.payload["metin"], govde=n.payload["govde"],
                  gecerlilik_bas=n.payload["gecerlilik_bas"],
                  gecerlilik_bit=n.payload["gecerlilik_bit"])
            for n in cevap.points
        ]


def koleksiyon_adi(gomucu: str, strateji: str, onek: int | None) -> str:
    """Ör. belgeler__bge-m3__bolum__o4 — her ayar kombinasyonu ayrı koleksiyon."""
    return f"belgeler__{gomucu}__{strateji}__o{onek or 0}"
