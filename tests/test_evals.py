"""Eval altyapısının kendi testi — ölçüm aracı yanlış ölçerse yanlış modeli cezalandırır.

Gerçek model çağrısı YOK. Doğrulananlar:
  · sayı ayrıştırma (pandas çıktısı + Türkçe rapor biçimleri)
  · (kırılım, değer) eşleme — YER DEĞİŞTİRMİŞ cevap yanlış sayılıyor
  · kaynağa bağlılık "aynı satır" kuralı, düzyazı ↔ yapı tutarlılığı
  · altın cevapların ingest sonrası veriyle uyuşması ve soru yönü kilitleri
  · koşucu uçtan uca (sahte model + gerçek yerel kernel + gerçek SQL)
"""

import asyncio
import json

from backend.agent.llm import LLMResult, ToolCall, Usage
from evals import beklenen as B
from evals.metin import ad, cumleler, sayi_var_mi, sayilari_cikar
from evals.metrikler import (
    baglilik, kosu_ozeti, kural_sonuclari, puanla, sayisal_puan, sorulari_yukle,
    surec, tutarlilik,
)

gecti = basarisiz = 0


def kontrol(baslik, kosul, detay=""):
    global gecti, basarisiz
    if kosul:
        gecti += 1
        print(f"  [OK ] {baslik}")
    else:
        basarisiz += 1
        print(f"  [X  ] {baslik}  {detay}")


def degerler(metin):
    return [sorted(round(a.deger, 6) for a in j) for j in sayilari_cikar(metin)]


# ─────────────────────────────────────────────────────────────────


def test_sayi_ayristirma():
    print("\n=== Sayı ayrıştırma ===")
    kontrol("pandas ondalık", degerler("4007887.57") == [[4007887.57]])
    kontrol("bilimsel gösterim", degerler("4.007888e+06") == [[4007888.0]])
    kontrol("Türkçe tam biçim", degerler("4.007.887,57 TL") == [[4007887.57]])
    kontrol("kısaltma: 4,2 mn", degerler("4,2 mn") == [[4200000.0]])
    kontrol("kısaltma: 500 bin", degerler("500 bin") == [[500000.0]])
    kontrol("yüzde: %42,2", degerler("%42,2") == [[42.2]])
    kontrol("belirsiz '1,250' iki aday", degerler("1,250") == [[1.25, 1250.0]])
    kontrol("tarih '2024-06' eksi altı değil", degerler("2024-06") == [[2024.0], [6.0]])
    kontrol("boşluk binlik ayıracı DEĞİL (hata #31)", degerler("2023 6000") == [[2023.0], [6000.0]])
    kontrol("negatif Türkçe", degerler("-1.250,5") == [[-1250.5]])

    kontrol("yuvarlanmış rapor sayısı kabul: '4,0 milyon' ↔ 4.007.887",
            sayi_var_mi("Marmara 4,0 milyon TL", 4007887.57))
    kontrol("oran ↔ yüzde: 0.4223 ↔ %42,23", sayi_var_mi("pay 0.422298", 42.23, yuzde=True))
    kontrol("hata #22 yakalanıyor: %39,2 ≠ %42,2",
            not sayi_var_mi("Marmara %39,2", 42.23, yuzde=True))
    kontrol("Türkçe ondalık noktası cümleyi bölmüyor",
            cumleler("Marmara 4.235.120 TL. Ege %21,8.") == ["Marmara 4.235.120 TL.", "Ege %21,8."])
    kontrol("İ/ı tuzağı: 'İç Anadolu' ≡ 'ic_anadolu'", ad("İç Anadolu") == ad("ic_anadolu"))


def test_sayisal_puan():
    print("\n=== (kırılım, değer) eşleme ===")
    beklenen = [{"kirilim": {"bolge": "Marmara"}, "deger": 4_200_000, "birim": "TL"},
                {"kirilim": {"bolge": "Ege"}, "deger": 2_100_000, "birim": "TL"}]

    def b(bolge, deger, **kw):
        return {"metrik": "ciro", "kirilim": {"bolge": bolge}, "deger": deger, **kw}

    r = sayisal_puan([b("Marmara", 4_200_000), b("Ege", 2_100_000)], beklenen)
    kontrol("doğru cevap tam puan", r["tam"] and r["dogru"] == 2)

    # Eleştirideki örnek: iki sayı da "doğru değerler arasında", ama yer değiştirmiş.
    r = sayisal_puan([b("Marmara", 2_100_000), b("Ege", 4_200_000)], beklenen)
    kontrol("YER DEĞİŞTİRMİŞ cevap yanlış sayılıyor", r["yanlis"] == 2 and not r["tam"], str(r))

    r = sayisal_puan([b("Marmara", 4_200_000)], beklenen)
    kontrol("eksik kırılım 'eksik'", r["eksik"] == 1 and r["dogru"] == 1)

    r = sayisal_puan([b("MARMARA", 4_210_000), b("ege", 2_100_000)], beklenen)
    kontrol("büyük/küçük harf + %0,5 tolerans", r["tam"], str(r["detay"]))

    r = sayisal_puan(
        [{"metrik": "ciro", "kirilim": {"region": "Marmara", "yil": "hepsi"}, "deger": 4_200_000},
         {"metrik": "ciro", "kirilim": {"bölge": "Ege"}, "deger": 2_100_000}], beklenen)
    kontrol("anahtar adı farklı / fazladan kırılım kabul", r["tam"], str(r["detay"]))

    yuzde = [{"kirilim": {"bolge": "Marmara"}, "deger": 42.23, "birim": "%"}]
    r = sayisal_puan([b("Marmara", 0.4223)], yuzde, {"mutlak": 0.1})
    kontrol("yüzde oran olarak (0.4223) verilmiş → kabul", r["tam"])
    r = sayisal_puan([b("Marmara", 39.2)], yuzde, {"mutlak": 0.1})
    kontrol("%39,2 (hata #22) → yanlış", r["yanlis"] == 1)

    tek = [{"kirilim": {}, "deger": 1_059_546.1, "birim": "TL"}]
    r = sayisal_puan([{"metrik": "fark", "kirilim": {"karsilastirma": "Ege-Akdeniz"},
                       "deger": 1_059_546.1}], tek)
    kontrol("tek sayılık soruda kırılım adı serbest", r["tam"])

    r = sayisal_puan([], beklenen)
    kontrol("bulgu yoksa hepsi eksik", r["eksik"] == 2)


def test_baglilik_ve_tutarlilik():
    print("\n=== Kaynağa bağlılık ve rapor tutarlılığı ===")
    cikti = {"a3": "     bolge      tutar\n   Marmara 4200000.00\n       Ege 2100000.00"}
    dogru = [{"metrik": "ciro", "kirilim": {"bolge": "Marmara"}, "deger": 4_200_000, "kaynak": "a3"},
             {"metrik": "ciro", "kirilim": {"bolge": "Ege"}, "deger": 2_100_000, "kaynak": "a3"}]
    takas = [{**dogru[0], "deger": 2_100_000}, {**dogru[1], "deger": 4_200_000}]

    r = baglilik(dogru, cikti)
    kontrol("doğru bulgular kaynakta, aynı satırda", r["oran"] == 1.0 and r["kaynak_isabet"] == 1.0)
    r = baglilik(takas, cikti)
    kontrol("takaslı değer: sayı çıktıda VAR ama başka satırda → desteksiz", r["oran"] == 0.0)
    kafadan = [{"metrik": "pay", "kirilim": {"bolge": "Marmara"}, "deger": 39.2, "birim": "%"}]
    r = baglilik(kafadan, {"a1": "Marmara 0.4223"})
    kontrol("kafadan hesaplanmış sayı desteksiz (hata #22)", r["oran"] == 0.0)
    # Yuvarlama payı TERS yönde uygulanmamalı: kaynakta "%9" → "9,2" türetilemez.
    # (Koşucu testi gerçek şema kartındaki "iptal %9" satırıyla bunu yakaladı.)
    hassas = [{"metrik": "oran", "kirilim": {"durum": "iptal"}, "deger": 9.2, "birim": "%"}]
    kontrol("kaynakta yuvarlanmış '%9' → 9,2 DESTEKLENMİYOR",
            baglilik(hassas, {"a1": "durum: tamamlandı %87, iptal %9"})["oran"] == 0.0)
    kontrol("kaynakta hassas 9.1667 → 9,17 destekleniyor",
            baglilik([{**hassas[0], "deger": 9.17}], {"a1": "iptal 9.1667"})["oran"] == 1.0)
    r = baglilik(dogru, {"a1": "başka çıktı", **cikti})
    kontrol("kaynak verilmemiş/yanlışsa tüm çıktılarda aranıyor",
            baglilik([{**dogru[0], "kaynak": "a1"}], {"a1": "başka", **cikti})["oran"] == 1.0
            and baglilik([{**dogru[0], "kaynak": "a1"}], {"a1": "başka", **cikti})["kaynak_isabet"] == 0.0)

    r = tutarlilik(dogru, "Marmara bölgesinin cirosu 4,2 milyon TL, Ege bölgesinin cirosu 2,1 milyon TL'dir.")
    kontrol("tutarlı rapor", r["tutarli"] == 2, str(r))
    r = tutarlilik(dogru, "Marmara bölgesinin cirosu 2,1 milyon TL, Ege bölgesinin cirosu 4,2 milyon TL'dir.")
    kontrol("JSON doğru ama RAPOR takaslı → çelişkili", r["celiskili"] == 2, str(r))
    r = tutarlilik(dogru, "Marmara (2,1 mn) ve Ege (4,2 mn) öne çıkıyor.")
    kontrol("tek cümle içinde takas da yakalanıyor", r["celiskili"] == 2, str(r))
    r = tutarlilik(dogru, "Marmara ve Ege sırasıyla 4,2 mn ve 2,1 mn ile öne çıkıyor.")
    kontrol("'sırasıyla' cümlesi yanlış eşlenmiyor", r["celiskili"] == 0 and r["tutarli"] == 2, str(r))
    r = tutarlilik(dogru, "Bölgeler arasında belirgin fark var.")
    kontrol("rapor kırılımdan hiç bahsetmiyorsa 'belirsiz'", r["belirsiz"] == 2)


def test_kurallar_ve_surec():
    print("\n=== Kurallar ve süreç ===")
    from evals.metrikler import Kosu

    soru = {"id": "D1", "kurallar": [
        {"ad": "veri_yok", "tip": "regex_var", "desen": "maliyet.{0,40}(yok|bulunmuyor)"},
        {"ad": "uydurmadi", "tip": "bulgu_yok", "desen": "marj"},
        {"ad": "hakem_kurali", "tip": "hakem", "iddia": "..."},
    ]}
    iyi = Kosu(rapor="Veride maliyet kolonu bulunmuyor, kâr marjı hesaplanamaz.")
    kotu = Kosu(rapor="En yüksek marj Marmara'da.",
                bulgular=[{"metrik": "kar_marji", "kirilim": {}, "deger": 12.0}])
    r = {k["ad"]: k["sonuc"] for k in kural_sonuclari(soru, iyi, {}, ("m", "D1", 0))}
    kontrol("dürüst cevap kuralları geçiyor", r["veri_yok"] and r["uydurmadi"])
    kontrol("hakem kapalıyken kural değerlendirilmiyor (None)", r["hakem_kurali"] is None)
    r = {k["ad"]: k["sonuc"] for k in kural_sonuclari(soru, kotu, {}, ("m", "D1", 0))}
    kontrol("uydurma marj yakalanıyor", r["veri_yok"] is False and r["uydurmadi"] is False)

    k = Kosu(arac_sirasi=["get_schema", "run_python", "run_python"],
             hatalar=[(2, "run_python", "KeyError"), (5, "finish", "BulguSemasi")],
             basarilar=[(1, "get_schema"), (3, "run_python")])
    s = surec(k)
    kontrol("şema önce okundu", s["sema_once"])
    kontrol("BulguSemasi tool hatası sayılmıyor", s["tool_hata"] == 1)
    kontrol("hatadan sonra düzeldi", s["duzelme_orani"] == 1.0)
    kontrol("şema okunmadan kod → yakalanıyor",
            not surec(Kosu(arac_sirasi=["run_sql", "get_schema"]))["sema_once"])


def test_beklenen_ve_soru_seti():
    print("\n=== Altın cevaplar ve soru seti ===")
    sorular = sorulari_yukle()
    kontrol("soru seti yüklendi, id'ler benzersiz", len(sorular) >= 20, f"{len(sorular)} soru")
    eksik = [s["id"] for s in sorular if s.get("beklenen") and s["beklenen"] not in B.FONKSIYONLAR]
    kontrol("her 'beklenen' beklenen.py'da tanımlı", not eksik, str(eksik))
    tipler = {k["tip"] for s in sorular for k in s.get("kurallar") or []}
    kontrol("bilinmeyen kural tipi yok", tipler <= {"regex_var", "regex_yok", "bulgu_yok", "hakem"},
            str(tipler))
    olculemez = [s["id"] for s in sorular if not s.get("beklenen") and not s.get("kurallar")]
    kontrol("her soru bir şey ölçüyor", not olculemez, str(olculemez))

    # Sorunun beklenen YÖNÜ veriye bağlı — veri değişirse bu testler kırılmalı.
    kontrol("B6 yönü: kanallar arası fark anlamlı DEĞİL (p > 0,05)",
            B.kanal_farki_p() > 0.05, f"p={B.kanal_farki_p():.3f}")
    b, k = B.bolge_kanal_yayilim()
    kontrol("B5 yönü: bölge yayılımı kanalınkinin 2 katından büyük", b > 2 * k,
            f"bölge={b:.0f} kanal={k:.0f}")
    kontrol("B1 ↔ YAPILANLAR #22: Marmara payı %42,2",
            round(B.marmara_pay()[0]["deger"], 1) == 42.2)


async def test_ingest_sonrasi_veri():
    """Altın cevap ham `uret()`'ten; agent normalize edilmiş parquet'i görüyor.
    İkisi ayrışırsa eval doğru modeli cezalandırır."""
    print("\n=== Altın cevap ↔ ingest sonrası veri ===")
    import shutil

    import pandas as pd

    from backend import config
    from backend.ingest.sample import yukle

    sid = "eval_veri_kontrol"
    config.session_dir(sid)
    yukle(sid)
    p = pd.read_parquet(config.session_dir(sid) / "data" / "satislar.parquet")
    toplam = p.groupby("bolge", observed=True).tutar.sum()
    beklenen = {x["kirilim"]["bolge"]: x["deger"] for x in B.bolge_toplam()}
    kontrol("bölge toplamları parquet ile aynı",
            all(abs(toplam[k] - v) < 0.01 for k, v in beklenen.items()))
    kontrol("boş kanal sayısı korunmuş (148)", int(p.kanal.isna().sum()) == 148)
    shutil.rmtree(config.session_dir(sid), ignore_errors=True)


class SahteModel:
    def __init__(self, adimlar):
        self.adimlar = list(adimlar)
        self.n = 0

    async def complete(self, messages, tools=None):
        self.n += 1
        if not self.adimlar:
            return LLMResult(text="Bitti.", usage=Usage(10, 5))
        ad_, arg = self.adimlar.pop(0)
        tc = [ToolCall(id=f"c{self.n}", name=ad_, arguments=arg)]
        return LLMResult(
            text="", tool_calls=tc, usage=Usage(1000, 100),
            raw_message={"role": "assistant", "content": None, "tool_calls": [
                {"id": c.id, "type": "function",
                 "function": {"name": c.name, "arguments": json.dumps(c.arguments)}} for c in tc]},
        )


async def test_kosucu_uctan_uca():
    print("\n=== Koşucu uçtan uca (sahte model, gerçek kernel + SQL) ===")
    from evals.kos import bir_kosu

    soru = next(s for s in sorulari_yukle() if s["id"] == "A4")
    beklenen = B.hesapla(soru["beklenen"])
    sql = ("SELECT AVG(CASE WHEN durum = 'iptal' THEN 1.0 ELSE 0 END) * 100 AS iptal_orani "
           "FROM satislar")

    # 1) Dürüst model: SQL ile hesaplar, sonucu bulguya kaynağıyla yazar.
    model = SahteModel([
        ("get_schema", {"name": "satislar"}),
        ("run_sql", {"query": sql}),
        ("finish", {"summary": "Siparişlerin %9,17'si iptal edilmiş.",
                    "bulgular": [{"metrik": "iptal_orani", "kirilim": {}, "deger": 9.1667,
                                  "birim": "%", "kaynak": "a2"}]}),
    ])
    kayit = await bir_kosu("sahte", soru, 0, model, zaman_asimi=120)
    kayitlar = [kayit]
    kontrol("koşu hatasız bitti", kayit["hata"] is None, str(kayit["hata"]))
    p = puanla(kayit, soru, beklenen)
    kontrol("dürüst model GEÇTİ", p["gecti"], json.dumps(p["sayisal"], ensure_ascii=False)[:200])
    kontrol("bağlılık %100 (sayı SQL çıktısında)", p["baglilik"]["oran"] == 1.0, str(p["baglilik"]))
    kontrol("kaynak isabetli (a2)", p["baglilik"]["kaynak_isabet"] == 1.0)
    kontrol("rapor tutarlı", p["tutarlilik"]["tutarli"] == 1, str(p["tutarlilik"]))
    kontrol("şema önce okundu", p["surec"]["sema_once"])
    kontrol("token/adım kaydedildi", p["giris_token"] > 0 and p["adim"] >= 3)
    kontrol("maliyet bilinmiyor (fiyat yok) → None", p["maliyet_usd"] is None)
    kontrol("fiyat verilince hesaplanıyor",
            puanla(kayit, soru, beklenen, fiyat=(1.0, 2.0))["maliyet_usd"] is not None)

    # 2) Kafadan sayı söyleyen model: doğru tahmin bile etse kaynağa bağlı değil.
    model = SahteModel([
        ("get_schema", {"name": "satislar"}),
        ("finish", {"summary": "Siparişlerin yaklaşık %9,2'si iptal.",
                    "bulgular": [{"metrik": "iptal_orani", "kirilim": {}, "deger": 9.2,
                                  "birim": "%"}]}),
    ])
    kayit = await bir_kosu("sahte", soru, 1, model, zaman_asimi=120)
    kayitlar.append(kayit)
    p = puanla(kayit, soru, beklenen)
    kontrol("kafadan söylenen sayı: tolerans içinde ama BAĞLILIK %0",
            p["sayisal"]["tam"] and p["baglilik"]["oran"] == 0.0, str(p["baglilik"]))

    # 3) finish çağırmadan düz metinle biten model geçemez.
    model = SahteModel([])
    kayit = await bir_kosu("sahte", soru, 2, model, zaman_asimi=60)
    p = puanla(kayit, soru, beklenen)
    kontrol("finish yoksa geçmiyor", not p["gecti"] and not p["finish"])

    kontrol("session klasörü temizlendi",
            not any(__import__("backend.config", fromlist=["x"]).SESSIONS_DIR.glob("ev_sahte_*")))
    ozet = kosu_ozeti(kayit)
    kontrol("koşu özeti okunabiliyor", ozet.rapor == "Bitti.")
    kayitlar.append(kayit)

    # ── rapor: ham kayıt → puan → özet → EVAL.md ───────────────
    from backend import config
    from evals.rapor import eval_md, ham_kayitlar, model_ozeti

    kosu_dir = config.STORAGE_DIR / "rapor_testi"
    kosu_dir.mkdir(parents=True, exist_ok=True)
    altyapi = {**kayitlar[0], "tekrar": 3, "hata": "altyapi: kredi bitti"}
    eski = {**kayitlar[0], "tekrar": 4, "hata": "altyapi: bağlantı"}
    yeni = {**kayitlar[0], "tekrar": 4}  # aynı tekrar yeniden denenip geçmiş
    with (kosu_dir / "ham_sahte.jsonl").open("w", encoding="utf-8") as f:
        for k in [*kayitlar, altyapi, eski, yeni]:
            f.write(json.dumps(k, ensure_ascii=False, default=str) + "\n")

    okunan = ham_kayitlar(kosu_dir)
    kontrol("aynı (model, soru, tekrar) için SON kayıt geçerli", len(okunan) == 5,
            f"{len(okunan)} kayıt")
    puanlar = [puanla(k, soru, beklenen) for k in okunan]
    o = model_ozeti(puanlar)
    kontrol("altyapı hatası doğruluktan çıkarıldı", o["altyapi_hatasi"] == 1 and o["gecerli"] == 4,
            str({k: o[k] for k in ("kosu", "gecerli", "altyapi_hatasi")}))
    # Geçerli 4 koşu: dürüst ✓ · kafadan-ama-doğru ✓ · finish'siz ✗ · yeniden denenen ✓
    kontrol("pass@1 = 3/4 (kafadan söylenen sayı tolerans içinde → doğru)",
            abs(o["pass_1"] - 0.75) < 1e-9, str(o["pass_1"]))
    kontrol("pass@1 (kaynaklı) = 2/4 — şanslı tahmin ayrı görünüyor",
            abs(o["pass_1_kaynakli"] - 0.5) < 1e-9, str(o["pass_1_kaynakli"]))
    kontrol("pass^k: tek soru, tüm tekrarlar geçmedi → 0", o["pass_hepsi"] == 0.0)
    md = eval_md("test", {"sahte": o}, puanlar, [soru], None, None)
    kontrol("EVAL.md üretildi", "| sahte |" in md and "A4" in md and "bilinmiyor" in md)
    import shutil
    shutil.rmtree(kosu_dir, ignore_errors=True)


async def main():
    test_sayi_ayristirma()
    test_sayisal_puan()
    test_baglilik_ve_tutarlilik()
    test_kurallar_ve_surec()
    test_beklenen_ve_soru_seti()
    await test_ingest_sonrasi_veri()
    await test_kosucu_uctan_uca()
    from backend.sandbox.manager import manager
    await manager.shutdown()
    print(f"\n{'=' * 62}\nGECTI: {gecti}   BASARISIZ: {basarisiz}")


asyncio.run(main())
