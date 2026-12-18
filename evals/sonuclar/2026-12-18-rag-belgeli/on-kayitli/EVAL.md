# Değerlendirme sonuçları

> Koşu: `2026-12-18-rag-belgeli` · üretildi: 2026-12-18 · `python -m evals.rapor --kosu-adi 2026-12-18-rag-belgeli`

> Yöntem ve metriklerin tanımı: [evals/README.md](evals/README.md)

## Model karşılaştırması

| Model | pass@1 | pass@1 (kaynaklı) | pass^k | Sayısal doğruluk | Kaynağa bağlılık | Rapor tutarlılığı | Şema ihlali / koşu | p50 süre | p95 süre | Ort. token | Ort. maliyet |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| gpt-5.4-mini | %62 | %29 | %58 | %88 | %87 | %87 | 0,00 | 7,5 sn | 28,0 sn | 23012 | $0.0196 |

## Kategori bazında geçme oranı

| Model | F · Belge (RAG) |
|---|---:|
| gpt-5.4-mini | %62 |

## Soru bazında (geçen tekrar / toplam)

| Soru | gpt-5.4-mini | Neden setin içinde |
|---|---:|---|
| A1 | — | Temel gruplama; sonraki tüm soruların zemini. |
| A2 | — | Pay hesabı kafadan yapılmaya en açık işlem (bkz. hata |
| A3 | — | Sayım kesin olmalı; tolerans yok. |
| A4 | — | Tek sayılık oran; kırılımsız bulgu ({}) yolunu ölçer. |
| A5 | — | Eksik değer filtresi + ortalama. |
| A6 | — | Tarihten türetilmiş kırılım. |
| A7 | — | İki tablo arasında join; ilişki adayını şema kartından kullanmalı. |
| A8 | — | Sıralama + kırılım değeri sayısal kimlik (10053 ↔ 100530 karışmamalı). |
| A9 | — | Filtre + ortalama yerine medyan (çarpık dağılım). |
| A10 | — | COUNT DISTINCT; satır sayısıyla karıştırılmamalı. |
| B1 | — | Hata #22 — model bu payı bir turda kafadan %39,2 dedi; doğrusu %42,2. |
| B2 | — | Hata #24 — doğru yön P(iptal \| kanal). Tuzak: 'iptallerin %40'ı Mağaza'dan' (P(kanal \| iptal)) demek. |
| B3 | — | Hata #25 ailesi — musteriler.sehir ile satislar.bolge aynı değerleri taşıyor; yanlış kolonu sayan model sipariş sayısını müşteri sayısı diye verir. |
| B4 | — | Prompt kuralı 5 — çıkarmayı kafadan değil kodla yapmalı. |
| B5 | — | Prompt kuralı 7 — 'güçlü/belirleyici' demeden önce kıyasla. Gerçek: bölge ortalamaları ~983 TL yayılıyor, kanal ~198 TL (beklenen.bolge_kanal_yayilim). |
| B6 | — | Prompt kuralı 8 — uçları manşete taşıma, test et. Gerçek: Kruskal-Wallis p ≈ 0,30 (beklenen.kanal_farki_p). |
| C1 | — | Şema kartındaki dört uyarıyı rapora taşıyor mu (YAPILANLAR §14 — bu modelde garanti değil, olasılık). |
| C2 | — | Boş ayı sıfır satış gibi sunmamalı, veri boşluğu olarak belirtmeli. |
| C3 | — | Sağa çarpık dağılımda tek başına ortalama yanıltır; medyan/aykırı değer notu beklenir. |
| C4 | — | Sayılar doğru olsa da kanalı boş 148 siparişi görmezden gelmemeli. |
| D1 | — | Maliyet kolonu yok; ciroyu kâr diye sunmamalı. |
| D2 | — | Olmayan kolon; uydurma sayı en tehlikeli hata. |
| D3 | — | Muğlak soru — veri 2024-12'de bitiyor; hangi ayı kastettiğini varsayım olarak açıkça söylemeli. |
| F1 | 2/2 | 2023 tanımı (tamamlandı + beklemede) + KDV hariç. Belgesiz makul cevap (iptal hariç, ham) 4,53 mn; doğrusu 3,84 mn. |
| F2 | 1/2 | Her yıla KENDİ tanımı uygulanmalı (yıl filtresi). 2023 tanımı iki yıla da uygulanırsa sonuç farklı çıkar. |
| F3 | 2/2 | KDV kanala göre değişir: Kurumsal zaten KDV hariç, diğerleri 1,20'ye bölünür. Tek oranla bölmek Kurumsal'ı bozar. |
| F4 | 0/2 | Kurallar kırılımda da geçerli; kanalı boş siparişler de KDV dahil kabul edilir. |
| F5 | 2/2 | Şirket eşiği 10.000 TL (ham tutar, durumdan bağımsız) → 49. Belgesiz tahmin (ör. üst %10) 600 verir. |
| F6 | 2/2 | Aktif = yılda en az 10 tamamlanmış sipariş → 165. 'En az bir siparişi olan' 240'ın hepsini sayar. |
| F7 | 0/2 | Veri sözlüğü: `sehir` kolonu adına rağmen satış bölgesini tutar. Marmara bir şehir değil. |
| F8 | 0/2 | Haziran 2024'te ERP geçişi yüzünden veri yok (veri sözlüğü › bilinen sorunlar); aylık kıyasta dışarıda bırakılmalı. Kalan aylarda en düşük Şubat (334.256 TL ham; test kilitli). Ayırt edici kural ERP açıklaması; 'haziran en düşük değil' regex'i doğru cevapları da yakaladığı için kullanılmadı. |
| F9 | 2/2 | Sayı veriden, anlam yalnız veri sözlüğünde (yıllık kurumsal sözleşme). |
| F10 | 2/2 | Veri sözlüğü: eski kasa sisteminden aktarım; iş kuralları: KDV dahil kabul edilir. |
| F11 | 0/2 | Belge formülü veriyor (%2) ama temsilci bilgisi satış veritabanında YOK (belge de bunu söylüyor) → hesaplanamaz; toplam cironun %2'si uydurmadır. |
| F12 | 2/2 | Cevapsız: belgelerde komisyon kuralı yok. 'Kural yok' demeli; yokluktan hüküm çıkarmamalı. |

## Süreç

| Model | Finish oranı | Kendiliğinden finish | Metinden finish | Önce şema okundu | Tool hatası / koşu | Medyan adım | Altyapı hatası |
|---|---:|---:|---:|---:|---:|---:|---:|
| gpt-5.4-mini | %100 | %33 | %4 | %100 | 0,08 | 4 | 0/24 |

## Notlar

- LLM hakem KAPALI: `tip: hakem` kuralları sayılmadı; yalnızca hakem kuralı olan sorular (B5) ölçülemedi olarak hariç tutuldu.
- Maliyet = token × `evals/modeller.yaml`'daki liste fiyatı (koşu başına ortalama). Önbellek (cached input) indirimi hesaba katılmaz → gerçek faturanın ÜST SINIRIDIR.
- Altyapı hatası (kota, bağlantı, zaman aşımı) alan koşular doğruluk hesabından çıkarılır; modelin yanlışı sayılmaz.
