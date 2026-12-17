"""Anlam vektörü (embedding) üreticileri.

Embedding: metni, anlamca yakın metinler birbirine yakın düşecek şekilde
bir sayı dizisine (vektöre) çevirmek. "ciro" ile "hasılat" kelimeleri ortak
harf taşımasa da vektörleri yakındır — kelime aramasının kaçırdığını bulur.

İki seçenek (R3'te kıyaslanır):
  bge-m3       : yerel (BAAI/bge-m3, 1024 boyut). Ücretsiz; metin makineden
                 ÇIKMAZ (KVKK açısından önemli). İlk kullanımda model iner.
  openai-small : text-embedding-3-small (1536 boyut). Ücretli; metin OpenAI'a
                 gider. Harcanan token sayılır ki maliyet ölçülebilsin.

Ağır paketler (sentence-transformers, openai) fonksiyon içinde import edilir.
"""

from __future__ import annotations

from typing import Protocol


class Gomucu(Protocol):
    ad: str
    boyut: int
    token: int   # şimdiye kadar harcanan (ücretli modelde maliyet için; yerelde 0)

    def belgeler(self, metinler: list[str]) -> list[list[float]]: ...
    def sorgu(self, metin: str) -> list[float]: ...


class BgeM3:
    ad = "bge-m3"
    boyut = 1024

    def __init__(self):
        from sentence_transformers import SentenceTransformer
        self.model = SentenceTransformer("BAAI/bge-m3", device="cpu")
        self.token = 0

    def _kodla(self, metinler: list[str]) -> list[list[float]]:
        # normalize → kosinüs benzerliği = iç çarpım; skorlar 0-1 arası okunur.
        v = self.model.encode(metinler, normalize_embeddings=True, batch_size=16)
        return v.tolist()

    def belgeler(self, metinler):
        return self._kodla(metinler)

    def sorgu(self, metin):
        # bge-m3 sorgu için özel bir önek ("query: ...") istemez.
        return self._kodla([metin])[0]


class OpenAISmall:
    ad = "openai-small"
    boyut = 1536
    MODEL = "text-embedding-3-small"

    def __init__(self):
        from openai import OpenAI

        from backend import config
        if not config.API_KEY:
            raise RuntimeError("OPENAI_API_KEY yok — openai-small kullanılamaz")
        self.istemci = OpenAI(api_key=config.API_KEY)
        self.token = 0

    def _kodla(self, metinler: list[str]) -> list[list[float]]:
        y = self.istemci.embeddings.create(model=self.MODEL, input=metinler)
        self.token += y.usage.total_tokens
        return [d.embedding for d in sorted(y.data, key=lambda d: d.index)]

    def belgeler(self, metinler):
        return self._kodla(metinler)

    def sorgu(self, metin):
        return self._kodla([metin])[0]


GOMUCULER = {"bge-m3": BgeM3, "openai-small": OpenAISmall}


def gomucu_kur(ad: str) -> Gomucu:
    if ad not in GOMUCULER:
        raise ValueError(f"bilinmeyen gömücü: {ad} (seçenekler: {list(GOMUCULER)})")
    return GOMUCULER[ad]()
