# İş Kuralları ve Hesaplama Tanımları

Bu belge raporlarda kullanılan resmi tanımları içerir.
Kolonların anlamı için "Veri Sözlüğü" belgesine bakınız.

## Ciro tanımı (2023)

Geçerlilik: 2023 yılı siparişleri.
2023 yılı cirosuna durumu tamamlandı veya beklemede olan siparişler dahil edilir.
İptal edilen siparişler 2023 cirosuna dahil edilmez.

## Ciro tanımı (2024 ve sonrası)

Geçerlilik: 2024 ve sonraki yılların siparişleri.
2024 yılından itibaren ciroya yalnızca durumu tamamlandı olan siparişler dahil edilir.
Beklemede ve iptal durumundaki siparişler 2024 ve sonrası ciroya dahil edilmez.

## İadeler

İadeler cirodan düşülür.
Ciroya dahil olan durumdaki negatif tutarlı satırlar toplama olduğu gibi katılır; böylece iade tutarı kendiliğinden düşmüş olur.

## KDV

Şirket ciroyu KDV hariç raporlar.
Kurumsal kanalın tutarları sisteme KDV hariç girilir.
Mağaza, Online ve Bayi kanallarının tutarları sisteme KDV dahil girilir ve KDV oranı yüzde 20'dir.
KDV dahil girilmiş tutarlar 1,20'ye bölünerek KDV hariç tutara çevrilir.
Kanalı boş olan siparişlerin tutarları KDV dahil kabul edilir.

## Büyük sipariş

Tutarı 10.000 TL ve üzerinde olan sipariş büyük sipariş sayılır.
Büyük sipariş sınıflandırmasında `tutar` kolonunun ham değeri kullanılır; KDV düzeltmesi yapılmaz ve sipariş durumuna bakılmaz.

## Aktif müşteri

Bir müşteri, ilgili takvim yılında en az 10 tamamlanmış siparişi varsa o yıl için aktif müşteri sayılır.
Tek siparişi olan veya yalnızca iptal edilmiş siparişleri olan müşteriler aktif sayılmaz.

## Satış primi

Satış temsilcisinin primi, kendi tamamlanmış siparişlerinin aylık toplamının yüzde 2'sidir.
Prim hesabı insan kaynakları sistemindeki temsilci kayıtlarıyla yapılır ve satış veritabanında temsilci bilgisi bulunmaz.

## Müşteri iade politikası

Müşteriler teslimattan sonraki 14 gün içinde ürünü iade edebilir.
Kurumsal sözleşmeli müşterilerde iade süresi sözleşmede ayrıca belirlenir.

## Stok sayımı

Depolarda her çeyrek sonunda tam stok sayımı yapılır.
Sayım farkları depo sorumlusu tarafından muhasebeye bildirilir.

## Personel izinleri

Yıllık izin talepleri en az iki hafta önceden insan kaynakları sistemine girilir.
Satış ekibinde aynı bölgeden iki kişi aynı hafta izne çıkamaz.
