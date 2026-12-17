# Veri Sözlüğü — Satış Veritabanı

Bu belge satış veritabanındaki tabloların ve kolonların ne anlama geldiğini açıklar.
Kurallar ve hesaplama tanımları için "İş Kuralları" belgesine bakınız.

## satislar tablosu

Her satır tek bir siparişi temsil eder.
`siparis_no` siparişin benzersiz numarasıdır.
`siparis_tarihi` siparişin sisteme girildiği gündür; yıl ve ay hesapları bu kolona göre yapılır.
`musteri_no` siparişi veren müşterinin numarasıdır ve musteriler tablosundaki `musteri_no` ile eşleşir.
`bolge` siparişin teslim edildiği satış bölgesidir.
`kanal` siparişin geldiği satış kanalıdır: Mağaza, Online, Bayi veya Kurumsal.
`kanal` kolonunun boş olduğu siparişler eski kasa sisteminden aktarılmıştır ve kanal bilgisi kaybolmuştur.
`adet` siparişteki ürün sayısıdır.
`tutar` siparişin Türk lirası cinsinden tutarıdır.
Negatif `tutar` değerleri iadeyi gösterir; iade ayrı bir durum olarak değil, eksi tutarlı satır olarak kaydedilir.
`durum` siparişin son durumudur ve üç değer alır: tamamlandı, iptal, beklemede.
`aciklama` satış temsilcisinin serbest notudur ve çoğu siparişte boştur.
`aciklama` kolonundaki "sözleşmeli fiyat" notu, fiyatın yıllık kurumsal sözleşmeden geldiğini belirtir.

## musteriler tablosu

Her satır tek bir müşteri firmayı temsil eder.
`unvan` müşterinin ticari unvanıdır.
`segment` müşterinin sınıfıdır: kurumsal, kobi veya bireysel.
`sehir` kolonu, adına rağmen şehir değil müşterinin bağlı olduğu satış bölgesini tutar.
`kayit_tarihi` müşterinin sisteme ilk kaydedildiği gündür.

## Bilinen veri sorunları

Haziran 2024 için hiç kayıt yoktur, çünkü o ay yeni ERP sistemine geçiş yapılmış ve siparişler aktarılamamıştır.
Haziran 2024'teki boşluk satış yapılmadığı anlamına gelmez; aylık karşılaştırmalarda bu ay dışarıda bırakılmalıdır.
