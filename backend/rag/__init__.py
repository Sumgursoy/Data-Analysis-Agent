"""Belge araması (RAG) — veri sözlüğü ve iş kuralları gibi belgelerden bilgi bulma.

Parçalar:
  parcala.py : markdown belgeyi parçalara böler, geçerlilik yılını çıkarır
  bm25.py    : Türkçe kelime araması için seyrek (sparse) vektör
  gomme.py   : anlam vektörü (bge-m3 yerel / OpenAI)
  depo.py    : Qdrant'a yazma ve arama (dense / bm25 / hibrit + yıl filtresi)

Paketler isteğe bağlı (backend/requirements-rag.txt); bu yüzden ağır
importlar fonksiyonların içinde yapılır — paket yoksa uygulama yine açılır.
"""
