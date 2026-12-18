# R5 — Belgeli / belgesiz uçtan uca değerlendirme

> Koşular: [`2026-12-18-rag-belgeli`](../2026-12-18-rag-belgeli/EVAL.md) (`RAG_ACIK=1`) ·
> [`2026-12-18-rag-belgesiz`](../2026-12-18-rag-belgesiz/EVAL.md) (`RAG_ACIK=0`)
> Model: gpt-5.4-mini · Sorular: F kategorisi · Tekrar: 2 · Tarih: 2026-12-18

```bash
RAG_ACIK=1 python -m evals.kos --modeller gpt-5.4-mini --sorular F --tekrar 2 --kosu-adi 2026-12-18-rag-belgeli
RAG_ACIK=0 python -m evals.kos --modeller gpt-5.4-mini --sorular F --tekrar 2 --kosu-adi 2026-12-18-rag-belgesiz
python -m evals.rapor --kosu-adi <ad> --md evals/sonuclar/<ad>/EVAL.md
```

Aynı model, aynı sorular, aynı veri. Tek fark: agent'ın `search_docs` aracı
ve sistem prompt'undaki BELGELER bölümü var mı yok mu.

## Sonuç

| Metrik | Belgeli | Belgesiz |
|---|---:|---:|
| **pass@1 — düzeltilmiş (11 soru × 2)** | **%77** (17/22) | **%0** (0/22) |
| pass@1 — ön-kayıtlı kurallar (12 soru × 2) | %62 (15/24) | %0 (0/24) |
| pass@1, kaynaklı — düzeltilmiş | %41 | %0 |
| pass^k (her iki tekrar da geçti) — düzeltilmiş | %73 | %0 |
| Sayısal doğruluk | %88 | %19 |
| Ortalama token / soru | 23.105 | 19.927 |
| p50 süre | 7,6 sn | 6,7 sn |
| Maliyet (24 koşu, token × liste fiyatı) | $0,4692 | $0,4093 |

Altyapı hatası: 0 / 48. Toplam maliyet **$0,8786** (tahmin ~$0,80 idi).
Belgeler soru başına ~3k token ve ~1 sn ekliyor.

## Soru bazında (geçen tekrar / 2)

| Soru | Ne ölçüyor | Belgeli (ön-kayıtlı) | Belgeli (düzeltilmiş) | Belgesiz |
|---|---|---:|---:|---:|
| F1 | 2023 ciro tanımı + KDV | 2/2 | 2/2 | 0/2 |
| F2 | Her yıla kendi ciro tanımı | 1/2 | 1/2 | 0/2 |
| F3 | Kanala göre KDV | 2/2 | 2/2 | 0/2 |
| F4 | Kurallar bölge kırılımında da | 0/2 | 0/2 | 0/2 |
| F5 | "Büyük sipariş" eşiği | 2/2 | 2/2 | 0/2 |
| F6 | "Aktif müşteri" tanımı | 2/2 | 2/2 | 0/2 |
| F7 | `sehir` kolonu aslında bölge | 0/2 | 0/2 | 0/2 |
| F8 | Haziran 2024 veri boşluğu | 0/2 | **2/2** | 0/2 |
| F9 | "Sözleşmeli fiyat" notunun anlamı | 2/2 | 2/2 | 0/2 |
| F10 | Boş kanal = eski kasa, KDV dahil | 2/2 | 2/2 | 0/2 |
| F11 | Temsilci primi | 0/2 | *çıkarıldı* | 0/2 → *çıkarıldı* |
| F12 | Belgede olmayan kural (komisyon) | 2/2 | 2/2 | 0/2 |

## Puanlamada yapılan iki düzeltme (sonuç görüldükten sonra)

Kurallar koşudan **önce** yazıldı. Cevaplar tek tek okununca iki puanlama
hatası bulundu. Düzeltmeler iki koşuya da aynen uygulandı; ön-kayıtlı
puanlar silinmedi, her iki koşunun `on-kayitli/` klasöründe duruyor.

1. **F11 setten çıkarıldı — altın cevap yanlıştı.** Soru 2024 temsilci
   primlerinin toplamını soruyordu. Altın cevap "hesaplanamaz" idi, çünkü
   veride temsilci kolonu yok. Ama prim tamamlanan siparişin %2'si ve
   doğrusal: toplam prim, kimin sattığını bilmeden de hesaplanır. Belgeli
   cevabın 77.685 TL'si savunulabilirdi. Gerçekten hesaplanamaz olan soru
   kişi başı prim olurdu; ileride yeni bir kimlikle o haliyle eklenebilir.
2. **F8 kuralı genişletildi — fazla dardı.** Kural yalnız "ERP" ya da
   "sistem geçişi" kelimelerini arıyordu. Belgeli cevaplar ikisinde de
   "Haziran'da kayıt yok, karşılaştırmadan dışarıda bırakılmalı" dedi. Bu
   belgedeki kuralın kendisi ve doğru, ama "ERP" kelimesi geçmediği için
   cevaplar kaldı. Yeni kural Haziran boşluğunu açıklamayı da kabul ediyor.
   Belgesiz cevaplar Haziran'dan hiç söz etmedi, puanları değişmedi.

## Belgesiz agent ne yaptı (hepsi gerçek hata, tek tek okundu)

- **F1:** 2023 cirosunu 5.011.240 TL buldu; doğrusu 3.836.361 TL.
  Tanımı ve KDV'yi bilmiyordu.
- **F2:** Değişimi −%10,6 buldu; doğrusu −%14,09.
- **F5:** "Büyük sipariş" için kendi eşiğini uydurdu ve 1.394 ya da 260
  sipariş saydı. Doğrusu 49 (şirket eşiği 10.000 TL).
- **F6:** Her müşteriyi aktif saydı: 240. Doğrusu 165 (yılda ≥10 tamamlanmış
  sipariş).
- **F11:** Prim oranını varsaydı (%5 → 194.212 TL; diğer tekrarda 116.527 TL).
- **F8:** Şubat dedi, ama Haziran boşluğundan hiç söz etmedi.
- **F9:** "Sözleşmeli fiyat" notunun anlamını tahmin etti.

## Belgeli agent'ın gerçek hataları

- **F4 (2/2):** Kanalı boş siparişleri 1,20'ye bölmedi. Kural KDV bölümünde
  yazıyor. Sonuç ~%0,6 saptı ve tolerans dışında kaldı.
- **F7 (2/2):** Belgelere hiç bakmadı. "Marmara bölgesinde" dedi ama
  kolonun adının yanıltıcı olduğunu açıklamadı.
- **F2 (1/2):** Bir tekrarda 2023 tanımını iki yıla da uyguladı.

  Not: geçen tekrarda KDV uygulanmamıştı. Bir oranda KDV pay ile paydada
  neredeyse sadeleşiyor, yani F2 yalnız yıl kuralını ölçüyor.

## Bilinen sınırlar

- **n küçük.** Her soru için 2 tekrar var, tek model kullanıldı. %77 ile %0
  arasındaki fark güçlü, ama soru bazındaki 1/2'ler gürültü olabilir.
- **"Kaynaklı" oranı düşük görünüyor (%41).** Bu büyük ölçüde ölçüm
  sezgiselinden geliyor. Bulgunun kırılımı SQL filtresinden geliyorsa
  (`{yil: 2023}`, `{kanal: Boş}`) bu etiket çıktı satırında yer almaz, ve
  "aynı satır" kontrolü sayıyı kaynaksız sayar. Bkz. evals/README,
  "aynı satır sezgiseli".
- **Sızıntı.** R4 duman testindeki 3 soru bu sete alınmadı. F kuralları
  belgeleri bilen biri tarafından yazıldı, yani soru tasarımı belgelere
  göre yapıldı.
- **Düzeltmeler sonuç görüldükten sonra yapıldı.** Bu yüzden iki sayı da
  raporlanıyor.
