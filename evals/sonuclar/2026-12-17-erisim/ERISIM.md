# Erişim benchmark'ı — 2026-12-17-erisim (2026-12-17)

LLM yok; yalnız arama sınanır. 21 sorgu (`evals/erisim_seti.yaml`), k=5. Parça sayısı: bölüm 15, cümle 47. Metrikler cevabı belgede olan sorular üzerinden; yıl soruları geçerlilik filtresiyle.

## Ana tablo (recall@3'e göre sıralı)

| Ayar | recall@1 | recall@3 | recall@5 | tam@5 | MRR | nDCG@5 | P@3 | arama ms |
|---|---:|---:|---:|---:|---:|---:|---:|---:|
| bge-m3 · bolum · hibrit · önek 4 | %94 | %100 | %100 | %100 | 1.00 | 1.00 | %37 | 4 |
| bge-m3 · bolum · hibrit · önek 5 | %94 | %100 | %100 | %100 | 1.00 | 1.00 | %37 | 3 |
| bge-m3 · cumle · dense | %89 | %100 | %100 | %100 | 1.00 | 1.00 | %41 | 2 |
| bge-m3 · cumle · hibrit · önek 4 | %89 | %100 | %100 | %100 | 1.00 | 1.00 | %41 | 5 |
| bge-m3 · cumle · hibrit · önek 5 | %89 | %100 | %100 | %100 | 1.00 | 1.00 | %41 | 5 |
| openai-small · bolum · hibrit · önek 5 | %89 | %100 | %100 | %100 | 0.97 | 0.98 | %37 | 4 |
| — · bolum · bm25 · önek 5 | %89 | %100 | %100 | %100 | 0.97 | 0.98 | %37 | 1 |
| — · bolum · bm25 · önek 4 | %89 | %100 | %100 | %100 | 0.96 | 0.97 | %37 | 1 |
| openai-small · bolum · hibrit · önek 4 | %83 | %100 | %100 | %100 | 0.94 | 0.96 | %37 | 4 |
| — · cumle · bm25 · önek 5 | %78 | %100 | %100 | %100 | 0.94 | 0.95 | %41 | 2 |
| openai-small · bolum · dense | %83 | %100 | %100 | %100 | 0.93 | 0.94 | %37 | 2 |
| openai-small · cumle · hibrit · önek 4 | %72 | %100 | %100 | %100 | 0.92 | 0.93 | %41 | 6 |
| openai-small · cumle · hibrit · önek 5 | %72 | %100 | %100 | %100 | 0.92 | 0.93 | %41 | 6 |
| bge-m3 · bolum · dense | %94 | %97 | %100 | %100 | 1.00 | 0.99 | %35 | 2 |
| openai-small · cumle · dense | %72 | %94 | %94 | %94 | 0.89 | 0.90 | %39 | 2 |
| — · cumle · bm25 · önek 4 | %67 | %94 | %100 | %100 | 0.88 | 0.91 | %39 | 2 |

## Soru türüne göre recall@3

| Ayar | kolay | eş anlamlı | yıl | çoklu |
|---|---:|---:|---:|---:|
| bge-m3 · bolum · hibrit · önek 4 | %100 | %100 | %100 | %100 |
| bge-m3 · bolum · hibrit · önek 5 | %100 | %100 | %100 | %100 |
| bge-m3 · cumle · dense | %100 | %100 | %100 | %100 |
| bge-m3 · cumle · hibrit · önek 4 | %100 | %100 | %100 | %100 |
| bge-m3 · cumle · hibrit · önek 5 | %100 | %100 | %100 | %100 |
| openai-small · bolum · hibrit · önek 5 | %100 | %100 | %100 | %100 |
| — · bolum · bm25 · önek 5 | %100 | %100 | %100 | %100 |
| — · bolum · bm25 · önek 4 | %100 | %100 | %100 | %100 |
| openai-small · bolum · hibrit · önek 4 | %100 | %100 | %100 | %100 |
| — · cumle · bm25 · önek 5 | %100 | %100 | %100 | %100 |
| openai-small · bolum · dense | %100 | %100 | %100 | %100 |
| openai-small · cumle · hibrit · önek 4 | %100 | %100 | %100 | %100 |
| openai-small · cumle · hibrit · önek 5 | %100 | %100 | %100 | %100 |
| bge-m3 · bolum · dense | %100 | %100 | %100 | %88 |
| openai-small · cumle · dense | %100 | %80 | %100 | %100 |
| — · cumle · bm25 · önek 4 | %100 | %80 | %100 | %100 |

## Yıl filtresinin etkisi (yıl soruları, recall@1)

| Ayar | filtresiz | filtreli |
|---|---:|---:|
| bge-m3 · bolum · hibrit · önek 4 | %100 | %100 |
| bge-m3 · bolum · hibrit · önek 5 | %100 | %100 |
| bge-m3 · cumle · dense | %100 | %100 |
| bge-m3 · cumle · hibrit · önek 4 | %100 | %100 |
| bge-m3 · cumle · hibrit · önek 5 | %100 | %100 |
| openai-small · bolum · hibrit · önek 5 | %100 | %100 |
| — · bolum · bm25 · önek 5 | %50 | %100 |
| — · bolum · bm25 · önek 4 | %100 | %100 |
| openai-small · bolum · hibrit · önek 4 | %100 | %100 |
| — · cumle · bm25 · önek 5 | %50 | %100 |
| openai-small · bolum · dense | %100 | %100 |
| openai-small · cumle · hibrit · önek 4 | %100 | %100 |
| openai-small · cumle · hibrit · önek 5 | %100 | %100 |
| bge-m3 · bolum · dense | %100 | %100 |
| openai-small · cumle · dense | %100 | %100 |
| — · cumle · bm25 · önek 4 | %50 | %50 |

## Cevapsız sorular: eşikle 'bulamadım' denebilir mi? (dense, top-1 skor)

| Ayar | cevaplı top-1 (min / medyan) | cevapsız top-1 (max) | cevapsızdan düşük skorlu cevaplı soru | en iyi eşik doğruluğu |
|---|---|---|---:|---:|
| bge-m3 · cumle · dense | 0.554 / 0.680 | 0.571 | 3 / 18 | %95 (eşik 0.554) |
| openai-small · bolum · dense | 0.415 / 0.602 | 0.563 | 5 / 18 | %95 (eşik 0.415) |
| bge-m3 · bolum · dense | 0.511 / 0.648 | 0.574 | 4 / 18 | %90 (eşik 0.511) |
| openai-small · cumle · dense | 0.471 / 0.641 | 0.557 | 4 / 18 | %95 (eşik 0.471) |

## Gömücü maliyeti

| Gömücü | token | maliyet | sorgu kodlama |
|---|---:|---:|---:|
| bge-m3 | 0 | 0.000000 $ | 285 ms |
| openai-small | 4,518 | 0.000090 $ | 246 ms |

Fiyat: 1M token başına USD, OpenRouter embedding listesi (2026-12-17). bge-m3 yerelde koşar: para yok, metin makineden çıkmaz.

**Sınırlar:** 21 sorgu (18 cevaplı, 3 cevapsız) küçük bir örnek; türlere göre kırılımda 2-7 sorgu düşüyor → tek sorgu ±%15-50 oynatır. Belgeler ve sorular aynı kişi tarafından yazıldı.
