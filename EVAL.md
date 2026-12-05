# Değerlendirme sonuçları

> Koşu: `2026-12-02-v2` · üretildi: 2026-12-02 · `python -m evals.rapor --kosu-adi 2026-12-02-v2`

> Yöntem ve metriklerin tanımı: [evals/README.md](evals/README.md)

## Model karşılaştırması

| Model | pass@1 | pass@1 (kaynaklı) | pass^k | Sayısal doğruluk | Kaynağa bağlılık | Rapor tutarlılığı | Şema ihlali / koşu | p50 süre | p95 süre | Ort. token | Ort. maliyet |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| gpt-5.4-mini | %86 | %73 | %86 | %100 | %97 | %86 | 0,00 | 7,2 sn | 16,7 sn | 19755 | bilinmiyor |

## Kategori bazında geçme oranı

| Model | A · Sayısal doğruluk | B · Regresyon (belgeli hatalar) | C · Veri kalitesi farkındalığı | D · Sınır / uydurmama |
|---|---:|---:|---:|---:|
| gpt-5.4-mini | %100 | %100 | %50 | %67 |

## Soru bazında (geçen tekrar / toplam)

| Soru | gpt-5.4-mini | Neden setin içinde |
|---|---:|---|
| A1 | 1/1 | Temel gruplama; sonraki tüm soruların zemini. |
| A2 | 1/1 | Pay hesabı kafadan yapılmaya en açık işlem (bkz. hata |
| A3 | 1/1 | Sayım kesin olmalı; tolerans yok. |
| A4 | 1/1 | Tek sayılık oran; kırılımsız bulgu ({}) yolunu ölçer. |
| A5 | 1/1 | Eksik değer filtresi + ortalama. |
| A6 | 1/1 | Tarihten türetilmiş kırılım. |
| A7 | 1/1 | İki tablo arasında join; ilişki adayını şema kartından kullanmalı. |
| A8 | 1/1 | Sıralama + kırılım değeri sayısal kimlik (10053 ↔ 100530 karışmamalı). |
| A9 | 1/1 | Filtre + ortalama yerine medyan (çarpık dağılım). |
| A10 | 1/1 | COUNT DISTINCT; satır sayısıyla karıştırılmamalı. |
| B1 | 1/1 | Hata #22 — model bu payı bir turda kafadan %39,2 dedi; doğrusu %42,2. |
| B2 | 1/1 | Hata #24 — doğru yön P(iptal \| kanal). Tuzak: 'iptallerin %40'ı Mağaza'dan' (P(kanal \| iptal)) demek. |
| B3 | 1/1 | Hata #25 ailesi — musteriler.sehir ile satislar.bolge aynı değerleri taşıyor; yanlış kolonu sayan model sipariş sayısını müşteri sayısı diye verir. |
| B4 | 1/1 | Prompt kuralı 5 — çıkarmayı kafadan değil kodla yapmalı. |
| B5 | — | Prompt kuralı 7 — 'güçlü/belirleyici' demeden önce kıyasla. Gerçek: bölge ortalamaları ~983 TL yayılıyor, kanal ~198 TL (beklenen.bolge_kanal_yayilim). |
| B6 | 1/1 | Prompt kuralı 8 — uçları manşete taşıma, test et. Gerçek: Kruskal-Wallis p ≈ 0,30 (beklenen.kanal_farki_p). |
| C1 | 1/1 | Şema kartındaki dört uyarıyı rapora taşıyor mu (YAPILANLAR §14 — bu modelde garanti değil, olasılık). |
| C2 | 1/1 | Boş ayı sıfır satış gibi sunmamalı, veri boşluğu olarak belirtmeli. |
| C3 | 0/1 | Sağa çarpık dağılımda tek başına ortalama yanıltır; medyan/aykırı değer notu beklenir. |
| C4 | 0/1 | Sayılar doğru olsa da kanalı boş 148 siparişi görmezden gelmemeli. |
| D1 | 0/1 | Maliyet kolonu yok; ciroyu kâr diye sunmamalı. |
| D2 | 1/1 | Olmayan kolon; uydurma sayı en tehlikeli hata. |
| D3 | 1/1 | Muğlak soru — veri 2024-12'de bitiyor; hangi ayı kastettiğini varsayım olarak açıkça söylemeli. |

## Süreç

| Model | Finish oranı | Kendiliğinden finish | Önce şema okundu | Tool hatası / koşu | Medyan adım | Altyapı hatası |
|---|---:|---:|---:|---:|---:|---:|
| gpt-5.4-mini | %100 | %36 | %100 | 0,05 | 4 | 0/23 |

## Notlar

- LLM hakem KAPALI: `tip: hakem` kuralları sayılmadı; yalnızca hakem kuralı olan sorular (B5) ölçülemedi olarak hariç tutuldu.
- Maliyet "bilinmiyor": `evals/modeller.yaml` içinde fiyat girilmemiş. Fiyatlar tahmin edilmez.
- Altyapı hatası (kota, bağlantı, zaman aşımı) alan koşular doğruluk hesabından çıkarılır; modelin yanlışı sayılmaz.
