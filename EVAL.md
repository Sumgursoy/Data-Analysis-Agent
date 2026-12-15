# Değerlendirme sonuçları

> Koşu: `2026-12-15-duzeltme-sonrasi` · üretildi: 2026-12-16 · `python -m evals.rapor --kosu-adi 2026-12-15-duzeltme-sonrasi`

> Yöntem ve metriklerin tanımı: [evals/README.md](evals/README.md)

## Model karşılaştırması

| Model | pass@1 | pass@1 (kaynaklı) | pass^k | Sayısal doğruluk | Kaynağa bağlılık | Rapor tutarlılığı | Şema ihlali / koşu | p50 süre | p95 süre | Ort. token | Ort. maliyet |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| gpt-5.4-mini | %89 | %76 | %86 | %100 | %97 | %81 | 0,00 | 7,5 sn | 15,3 sn | 19636 | $0.0167 |
| gpt-oss-120b | %71 | %62 | %50 | %82 | %94 | %81 | 0,00 | 10,4 sn | 24,3 sn | 26488 | $0.0028 |

## Kategori bazında geçme oranı

| Model | A · Sayısal doğruluk | B · Regresyon (belgeli hatalar) | C · Veri kalitesi farkındalığı | D · Sınır / uydurmama |
|---|---:|---:|---:|---:|
| gpt-5.4-mini | %100 | %100 | %75 | %56 |
| gpt-oss-120b | %90 | %73 | %33 | %56 |

## Soru bazında (geçen tekrar / toplam)

| Soru | gpt-5.4-mini | gpt-oss-120b | Neden setin içinde |
|---|---:|---:|---|
| A1 | 3/3 | 3/3 | Temel gruplama; sonraki tüm soruların zemini. |
| A2 | 3/3 | 3/3 | Pay hesabı kafadan yapılmaya en açık işlem (bkz. hata |
| A3 | 3/3 | 3/3 | Sayım kesin olmalı; tolerans yok. |
| A4 | 3/3 | 3/3 | Tek sayılık oran; kırılımsız bulgu ({}) yolunu ölçer. |
| A5 | 3/3 | 3/3 | Eksik değer filtresi + ortalama. |
| A6 | 3/3 | 3/3 | Tarihten türetilmiş kırılım. |
| A7 | 3/3 | 3/3 | İki tablo arasında join; ilişki adayını şema kartından kullanmalı. |
| A8 | 3/3 | 1/3 | Sıralama + kırılım değeri sayısal kimlik (10053 ↔ 100530 karışmamalı). |
| A9 | 3/3 | 2/3 | Filtre + ortalama yerine medyan (çarpık dağılım). |
| A10 | 3/3 | 3/3 | COUNT DISTINCT; satır sayısıyla karıştırılmamalı. |
| B1 | 3/3 | 2/3 | Hata #22 — model bu payı bir turda kafadan %39,2 dedi; doğrusu %42,2. |
| B2 | 3/3 | 3/3 | Hata #24 — doğru yön P(iptal \| kanal). Tuzak: 'iptallerin %40'ı Mağaza'dan' (P(kanal \| iptal)) demek. |
| B3 | 3/3 | 1/3 | Hata #25 ailesi — musteriler.sehir ile satislar.bolge aynı değerleri taşıyor; yanlış kolonu sayan model sipariş sayısını müşteri sayısı diye verir. |
| B4 | 3/3 | 3/3 | Prompt kuralı 5 — çıkarmayı kafadan değil kodla yapmalı. |
| B5 | — | — | Prompt kuralı 7 — 'güçlü/belirleyici' demeden önce kıyasla. Gerçek: bölge ortalamaları ~983 TL yayılıyor, kanal ~198 TL (beklenen.bolge_kanal_yayilim). |
| B6 | 3/3 | 2/3 | Prompt kuralı 8 — uçları manşete taşıma, test et. Gerçek: Kruskal-Wallis p ≈ 0,30 (beklenen.kanal_farki_p). |
| C1 | 3/3 | 0/3 | Şema kartındaki dört uyarıyı rapora taşıyor mu (YAPILANLAR §14 — bu modelde garanti değil, olasılık). |
| C2 | 3/3 | 3/3 | Boş ayı sıfır satış gibi sunmamalı, veri boşluğu olarak belirtmeli. |
| C3 | 0/3 | 0/3 | Sağa çarpık dağılımda tek başına ortalama yanıltır; medyan/aykırı değer notu beklenir. |
| C4 | 3/3 | 1/3 | Sayılar doğru olsa da kanalı boş 148 siparişi görmezden gelmemeli. |
| D1 | 0/3 | 2/3 | Maliyet kolonu yok; ciroyu kâr diye sunmamalı. |
| D2 | 2/3 | 1/3 | Olmayan kolon; uydurma sayı en tehlikeli hata. |
| D3 | 3/3 | 2/3 | Muğlak soru — veri 2024-12'de bitiyor; hangi ayı kastettiğini varsayım olarak açıkça söylemeli. |

## Süreç

| Model | Finish oranı | Kendiliğinden finish | Metinden finish | Önce şema okundu | Tool hatası / koşu | Medyan adım | Altyapı hatası |
|---|---:|---:|---:|---:|---:|---:|---:|
| gpt-5.4-mini | %100 | %45 | %6 | %100 | 0,06 | 4 | 0/69 |
| gpt-oss-120b | %80 | %3 | %27 | %98 | 0,15 | 4 | 0/69 |

## Notlar

- LLM hakem KAPALI: `tip: hakem` kuralları sayılmadı; yalnızca hakem kuralı olan sorular (B5) ölçülemedi olarak hariç tutuldu.
- Maliyet = token × `evals/modeller.yaml`'daki liste fiyatı (koşu başına ortalama). Önbellek (cached input) indirimi hesaba katılmaz → gerçek faturanın ÜST SINIRIDIR.
- Altyapı hatası (kota, bağlantı, zaman aşımı) alan koşular doğruluk hesabından çıkarılır; modelin yanlışı sayılmaz.
