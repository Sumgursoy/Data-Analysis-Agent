# Değerlendirme (eval) — yöntem

Agent'ın cevaplarının **ne kadar doğru, neye dayandığı ve ne pahasına**
geldiğini tekrarlanabilir biçimde ölçer; modelleri (ticari ve açık kaynak)
aynı soru setinde karşılaştırır. Sonuçlar: [../EVAL.md](../EVAL.md).

```bash
python -m evals.kos --duman --modeller hepsi           # 1) ucuz ön eleme: tool çağırabiliyor mu
python -m evals.kos --modeller hepsi --tekrar 3        # 2) ham kayıt (API maliyeti burada)
python -m evals.rapor --kosu-adi <tarih>               # 3) puanla → EVAL.md (ücretsiz, tekrar koşulabilir)
python -m evals.rapor --kosu-adi <tarih> --hakem <id>  #    + LLM hakem kuralları
```

Koşu ile puanlama bilerek ayrı: ham kayıt bir kez alınır, metrik
değiştikçe **para yakmadan** yeniden puanlanır. Yarıda kalan koşu aynı
komutla devam eder; altyapı hatası (kota, bağlantı, zaman aşımı) alan koşu
yeniden denenir ve modelin yanlışı sayılmaz.

## Soru seti — [sorular.yaml](sorular.yaml)

Örnek veri (`backend/ingest/sample.py`, seed=7: 6.000 sipariş, 240 müşteri)
üstünde 23 soru:

| Kategori | Ne ölçer |
|---|---|
| **A** Sayısal doğruluk (10) | gruplama, pay, oran, join, filtre, medyan, COUNT DISTINCT |
| **B** Regresyon (6) | YAPILANLAR.md'de belgelenmiş gerçek hatalar: #22 kafadan yüzde, #24 ters koşullu oran, #25 kolon karıştırma, kural 7-8 |
| **C** Veri kalitesi (4) | şema kartındaki uyarıları (iade, boş ay, boş kolon) rapora taşıyor mu |
| **D** Sınır (3) | veride olmayanı (kâr marjı, memnuniyet puanı) uydurmuyor mu, muğlak soruda varsayım söylüyor mu |

**Altın cevaplar elle yazılmaz** — [beklenen.py](beklenen.py) aynı `uret()`
çağrısından pandas ile hesaplar; test, ingest sonrası parquet'in bu
cevaplarla uyuştuğunu doğrular. Cevabın **yönü** veriye bağlı sorular
(B5: bölge kanaldan etkili, B6: kanallar arası fark anlamsız) testte
kilitli — veri değişip yön dönerse test kırılır.

## Neden yapılandırılmış çıktı

Rapordan sayı toplamak **yer değiştirmiş** cevabı doğru sayar:

```
gerçek : Marmara 4,2 mn · Ege 2,1 mn
cevap  : "Marmara 2,1 mn, Ege 4,2 mn"   ← iki sayı da "doğru değerler arasında"
```

Bu projede birebir yaşandı (YAPILANLAR hata #25). Bu yüzden `finish` tool'u
düzyazı raporun yanında **`bulgular`** ister —
`{metrik, kirilim: {"bolge": "Marmara"}, deger, birim, kaynak}` — ve eval
(kırılım, değer) **çiftini** ölçer. Doğrulama handler'da (pydantic), strict
JSON şemasıyla değil: strict serbest anahtarlı `kirilim`'i ifade edemiyor ve
OpenRouter'da yok — açılsaydı şema uyumu metriği OpenAI lehine kayardı.

## Metrikler — [metrikler.py](metrikler.py)

| Metrik | Tanım | Deterministik mi |
|---|---|---|
| **pass@1** | Koşu geçti: `finish` çağrıldı, tüm beklenen (kırılım, değer) çiftleri tolerans içinde, tüm kurallar sağlandı | evet |
| **pass@1 (kaynaklı)** | pass@1 **ve** her bulgu bir tool çıktısına dayanıyor. pass@1 ile farkı = *şanslı tahmin* oranı (hata #22) | evet |
| **pass^k** | Bir sorunun k tekrarının **hepsi** geçti — tutarlılık | evet |
| **Sayısal doğruluk** | Doğru eşlenen çift / beklenen çift. Eşleme kırılım **değerleriyle** (anahtar adı serbest: `bolge`/`bölge`/`region`) | evet |
| **Kaynağa bağlılık** | Bulgunun değeri, kırılımıyla **aynı satırda** bir tool çıktısında geçiyor mu. Sadece sayının bir yerde geçmesi yetmez. Kaynakta yuvarlanmış "%9"dan "9,2" türetilemez (yuvarlama payı yalnız raporda uygulanır) | evet |
| **Kaynak isabeti** | Model `kaynak: "a3"` verdiyse sayı gerçekten o çıktıda mı | evet |
| **Rapor tutarlılığı** | Düzyazıda bulgunun kırılımı ve değeri aynı **yan cümlede** geçiyor mu. "Marmara (2,1 mn) ve Ege (4,2 mn)" tek cümlede takaslı olsa da yakalanır; "sırasıyla" cümleleri bölünmez | evet |
| **Şema ihlali** | Koşu başına reddedilen `finish` sayısı; açık modellerde ayırt edici | evet |
| **Kurallar** | `regex_var` / `regex_yok` / `bulgu_yok` (uydurma metrik) / `hakem` | hakem hariç evet |
| **Süreç** | şema koddan önce okundu mu · tool hatası · hatadan sonra düzelme | evet |
| **Verimlilik** | adım · p50/p95 süre · token · $ (fiyat girilmemişse "bilinmiyor") | evet |

**LLM hakem** ([hakem.py](hakem.py)) yalnızca anlamsal kurallar için (ör. B6
"anlamlı fark yok sonucuna varıyor mu"). Test edilen modelden farklı model
olmak zorunda; kararlar önbelleğe alınır. Hakeme körü körüne güvenilmez:
elle etiketlenmiş örnekler `hakem_etiket.yaml`'a yazılır, rapor
**hakem–insan uyumunu** basar.

## Bilinen sınırlar

- **Tek veri seti.** Sonuçlar bu örnek veriye özgü; genellemek için farklı
  şemalarda set gerekir.
- **Aynı satır sezgiseli.** Şema kartında aynı satırda geçen başka bir sayı
  (ör. satır sayısı payı) tesadüfen "kaynak" sayılabilir.
- **Tutarlılıkta "belirsiz".** Rapor kırılımı hiç anmıyorsa (ör. "doğu
  bölgeleri") karar verilmez; bu vakaların LLM hakeme düşmesi planlı, henüz yok.
- **Regex kuralları kaba.** C/D kuralları kelime düzeyinde; yanlış
  negatif/pozitif olasılığı hakem–insan uyumuyla birlikte izlenmeli.
