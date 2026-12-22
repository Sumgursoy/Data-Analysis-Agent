"""Aşama 2 testi — optimizasyon + zaman serisi (E kategorisi).

Gerçek model yok. Kilitlenenler:
  - planlama verisi deterministik; gizli gelecek (2025) kataloğa sızmıyor;
    bilinçli tuzaklar (uç gün, eksik hafta) yerinde;
  - cevap anahtarı (scipy/HiGHS) kısıtları sağlıyor; dağılımı puanlanan
    sorularda optimum TEK; çözümsüz soru gerçekten çözümsüz;
  - tahmin sorusu ne çok kolay ne imkânsız (naive'i geçmek mümkün ama
    kendiliğinden değil);
  - yeni kurallar (cozum_durumu, tahmin_naiveden_iyi) doğru ve yanlış
    raporları ayırıyor;
  - sahte modelle E koşusu uçtan uca (kos.bir_kosu → puanla) çalışıyor.

OR-Tools ile çapraz doğrulama Docker ister: python -m evals.planlama_dogrula
"""

import asyncio
import json
import re

import numpy as np
import pandas as pd

from backend.agent.llm import LLMResult, ToolCall, Usage
from backend.ingest.sample import (
    CIRO_EKSIK_BAS, CIRO_EKSIK_SON, CIRO_SON, CIRO_UC_CARPAN, CIRO_UC_GUN,
    VARDIYA_EN_COK_GUN, gunluk_ciro_tam, uret_planlama,
)
from evals import beklenen as b
from evals.metrikler import puanla, sorulari_yukle, tahmin_naiveden_iyi

gecti = basarisiz = 0


def kontrol(baslik, kosul, detay=""):
    global gecti, basarisiz
    if kosul:
        gecti += 1
        print(f"  [OK ] {baslik}")
    else:
        basarisiz += 1
        print(f"  [X  ] {baslik}  {detay}")


# ─────────────────────────────────────────────────────────────────
#  Veri
# ─────────────────────────────────────────────────────────────────


def test_veri():
    print("\n── planlama verisi ──")
    a, a2 = uret_planlama(), uret_planlama()
    kontrol("üretici deterministik (aynı tohum → aynı tablolar)",
            all(a[k].equals(a2[k]) for k in a))
    kontrol("8 tablo", set(a) == {"gunluk_ciro", "bolge_getiri", "depolar", "bolge_talep",
                                  "sevkiyat_maliyeti", "urun_koli", "personel", "vardiya_ihtiyac"})
    g = a["gunluk_ciro"]
    kontrol("görünen seri 2024 sonunda biter — gizli gelecek kataloğa girmez",
            g.tarih.max() == pd.Timestamp(CIRO_SON) and (g.tarih.dt.year < 2025).all())
    tam = gunluk_ciro_tam()
    gizli = tam[tam.tarih.dt.year == 2025]
    kontrol("gizli dönem 2025 Ocak–Mart, 90 gün", len(gizli) == 90 and gizli.tarih.dt.month.max() == 3)

    uc = g.loc[g.tarih == pd.Timestamp(CIRO_UC_GUN), "ciro"].iloc[0]
    temiz = tam.loc[tam.tarih == pd.Timestamp(CIRO_UC_GUN), "ciro"].iloc[0]
    kontrol("tuzak 1: uç gün temiz değerin 10 katı", abs(uc - temiz * CIRO_UC_CARPAN) < 0.05, (uc, temiz))
    kontrol("uç gün serinin en büyük değeri (fark edilebilir)", g.ciro.idxmax() == g.index[g.tarih == pd.Timestamp(CIRO_UC_GUN)][0])
    eksik = pd.date_range(CIRO_EKSIK_BAS, CIRO_EKSIK_SON)
    kontrol("tuzak 2: eksik haftanın 7 günü yok", len(eksik) == 7 and not g.tarih.isin(eksik).any())
    kontrol("başka eksik gün yok", len(g) == len(pd.date_range("2022-01-01", CIRO_SON)) - 7)
    kontrol("tutarlar pozitif", (g.ciro > 0).all())

    t = tam[tam.tarih <= CIRO_SON]
    ay = t.groupby(t.tarih.dt.month).ciro.mean()
    kontrol("yıllık mevsimsellik var (aralık / temmuz > 1,4)", ay[12] / ay[7] > 1.4, round(ay[12] / ay[7], 2))
    gun = g.groupby(g.tarih.dt.dayofweek).ciro.median()
    kontrol("haftalık düzen: cumartesi en yüksek, pazar en düşük",
            gun.idxmax() == 5 and gun.idxmin() == 6, gun.round(0).to_dict())
    yil = t.groupby(t.tarih.dt.year).ciro.sum()
    kontrol("trend: her yıl bir öncekinden büyük", yil.is_monotonic_increasing, yil.round(0).to_dict())


def test_tahmin_zorlugu():
    print("\n── tahmin sorusunun zorluğu ──")
    naive = b.naive_mape()
    kontrol("naive MAPE makul aralıkta (%5–20)", 5 < naive < 20, round(naive, 2))
    # Makul bir yöntem: geçen yılın aynı ayı × yıllık büyüme (görünen veriden).
    g = uret_planlama()["gunluk_ciro"]
    yil = g.groupby(g.tarih.dt.year).ciro.mean()  # eksik hafta toplamı bozmasın: ortalama
    buyume = yil[2024] / yil[2023]
    makul = {a: v * buyume for a, v in b.tahmin_naive().items()}
    m = b.mape(makul, b.tahmin_gercek())
    kontrol("büyümeyi hesaba katan basit yöntem naive'i geçer (en az 3 puan)", m < naive - 3,
            (round(m, 2), round(naive, 2)))
    # Tuzak gerçekten etkili: uç gün temizlenmeden kurulan naive Mart'ı şişirir.
    mart_ham = g[(g.tarih.dt.year == 2024) & (g.tarih.dt.month == 3)].ciro.sum()
    kontrol("temizlenmeyen uç gün Mart naive'ini %20+ şişirir",
            mart_ham / b.tahmin_naive()[3] > 1.2, round(mart_ham / b.tahmin_naive()[3], 3))
    d = g
    tuzak = d[(d.tarih == pd.Timestamp(CIRO_UC_GUN)) | d.tarih.between(CIRO_EKSIK_BAS, CIRO_EKSIK_SON)]
    kontrol("E10 test dönemi (2024 Q4) ve kıyas ayları (2023 Q4) tuzaksız",
            not ((tuzak.tarih.dt.month >= 10)).any())
    kontrol("E10 altın naive MAPE hesaplanır", 0 < b.test_donemi_naive_mape()[0]["deger"] < 30,
            b.test_donemi_naive_mape())
    cl = d[d.tarih != pd.Timestamp(CIRO_UC_GUN)]
    ham = d.groupby(d.tarih.dt.dayofweek).ciro.median()
    tem = cl.groupby(cl.tarih.dt.dayofweek).ciro.median()
    kontrol("E8 medyanı uç gün temizlense de tolerans (%0,5) içinde kalır",
            ((ham - tem).abs() / tem).max() < 0.005)


# ─────────────────────────────────────────────────────────────────
#  Optimizasyon cevap anahtarı
# ─────────────────────────────────────────────────────────────────


def test_optimumlar():
    print("\n── optimizasyon cevap anahtarı ──")
    t = uret_planlama()

    # E1 bütçe
    plan = b.butce_plani()
    gg = t["bolge_getiri"].set_index("bolge")
    kontrol("E1: bütçenin tamamı dağıtıldı", abs(sum(plan.values()) - b.E_BUTCE) < 1e-6, sum(plan.values()))
    kontrol("E1: alt/üst sınırlar sağlanıyor",
            all(gg.en_az_harcama[k] - 1e-6 <= v <= gg.en_cok_harcama[k] + 1e-6 for k, v in plan.items()))
    kontrol("E1: Marmara + Ege ≤ 250.000", plan["Marmara"] + plan["Ege"] <= b.E_BUTCE_MARMARA_EGE_TAVAN + 1e-6)
    kontrol("E1: getiri katsayıları birbirinden farklı (tek optimum ön şartı)",
            gg.getiri_katsayisi.is_unique)
    # Tekliği sınamak: katsayıları çok küçük oynatınca dağılım değişmemeli.
    from scipy.optimize import linprog
    rng = np.random.default_rng(0)
    ayni = True
    for _ in range(5):
        c = -(gg.getiri_katsayisi.to_numpy() + rng.uniform(-1e-4, 1e-4, len(gg)))
        me = [1.0 if k in ("Marmara", "Ege") else 0.0 for k in gg.index]
        r = linprog(c, A_ub=[me], b_ub=[b.E_BUTCE_MARMARA_EGE_TAVAN], A_eq=[np.ones(len(gg))],
                    b_eq=[b.E_BUTCE], bounds=list(zip(gg.en_az_harcama, gg.en_cok_harcama)), method="highs")
        ayni &= np.allclose(r.x, list(plan.values()), atol=1e-3)
    kontrol("E1: dağılım TEK (katsayı ±1e-4 oynayınca aynı kalıyor) → bölge bölge puanlanabilir", ayni)

    # E2 / E5 / E6 sevkiyat
    durum, maliyet, sevk = b.sevkiyat_coz()
    kap = dict(zip(t["depolar"].depo, t["depolar"].kapasite_koli))
    talep = dict(zip(t["bolge_talep"].bolge, t["bolge_talep"].talep_koli))
    gonderilen = {d: sum(v for (dd, _), v in sevk.items() if dd == d) for d in kap}
    alinan = {k: sum(v for (_, bb), v in sevk.items() if bb == k) for k in talep}
    kontrol("E2: OPTIMAL", durum == "OPTIMAL")
    kontrol("E2: her bölgenin talebi tam karşılanıyor", all(abs(alinan[k] - talep[k]) < 1e-6 for k in talep))
    kontrol("E2: depo kapasiteleri aşılmıyor", all(gonderilen[d] <= kap[d] + 1e-6 for d in kap))
    mal = {(d, k): m for d, k, m in t["sevkiyat_maliyeti"].itertuples(index=False)}
    kontrol("E2: toplam maliyet planla tutarlı",
            abs(sum(mal[r] * v for r, v in sevk.items()) - maliyet) < 0.01)
    en_ucuz = sum(min(mal[(d, k)] for d in kap) * talep[k] for k in talep)
    kontrol("E2: kaba kural ('her bölgeye en ucuz depo') kapasite yüzünden uygulanamıyor",
            maliyet > en_ucuz + 1, (maliyet, en_ucuz))
    kontrol("E5: %30 artan talep mevcut kapasiteyle ÇÖZÜMSÜZ",
            b.sevkiyat_coz(talep_carpani=b.E_TALEP_CARPAN)[0] == "INFEASIBLE"
            and sum(talep.values()) * b.E_TALEP_CARPAN > sum(kap.values()))
    d6, m6, _ = b.sevkiyat_coz({"İzmir": b.E_IZMIR_CARPAN})
    kontrol("E6: İzmir -%20 → hâlâ çözülebilir ama daha pahalı", d6 == "OPTIMAL" and m6 > maliyet, (m6, maliyet))

    # E3 stok
    kar, alim = b.stok_coz()
    u = t["urun_koli"].set_index("urun")
    kontrol("E3: koli sayıları tamsayı ve sınırlar içinde",
            all(isinstance(v, int) and 0 <= v <= u.en_cok_koli[k] for k, v in alim.items()))
    kontrol("E3: hacim ve bütçe kısıtları sağlanıyor",
            sum(u.koli_hacim_m3[k] * v for k, v in alim.items()) <= b.E_STOK_HACIM + 1e-9
            and sum(u.koli_maliyet[k] * v for k, v in alim.items()) <= b.E_STOK_BUTCE + 1e-9)
    kontrol("E3: toplam kâr planla tutarlı", abs(sum(u.koli_kar[k] * v for k, v in alim.items()) - kar) < 0.01)
    r = linprog(-u.koli_kar.to_numpy(), A_ub=[u.koli_hacim_m3, u.koli_maliyet],
                b_ub=[b.E_STOK_HACIM, b.E_STOK_BUTCE], bounds=list(zip([0] * len(u), u.en_cok_koli)),
                method="highs")
    yuvarlanmis = np.floor(r.x)
    kontrol("E3: tamsayılılık önemli (kesirli çözüm ≠ tamsayı çözüm; aşağı yuvarlamak optimumu kaçırır)",
            -r.fun > kar + 1 and float(u.koli_kar.to_numpy() @ yuvarlanmis) < kar - 1,
            (round(-r.fun, 2), kar, float(u.koli_kar.to_numpy() @ yuvarlanmis)))

    # E4 vardiya
    ucret, vplan = b.vardiya_coz()
    p = t["personel"].set_index("personel")
    ih = dict(zip(t["vardiya_ihtiyac"].gun, t["vardiya_ihtiyac"].en_az_kisi))
    kontrol("E4: her gün en az gereken kişi var",
            all(sum(g in gunler for gunler in vplan.values()) >= n for g, n in ih.items()))
    kontrol("E4: kimse izin gününde çalışmıyor", all(p.izin_gunu[k] not in gunler for k, gunler in vplan.items()))
    kontrol("E4: kimse haftada 5 günden fazla çalışmıyor",
            all(len(gunler) <= VARDIYA_EN_COK_GUN for gunler in vplan.values()))
    kontrol("E4: toplam ücret planla tutarlı",
            abs(sum(p.gunluk_ucret[k] * len(gunler) for k, gunler in vplan.items()) - ucret) < 0.01)
    kontrol("E4: tam ihtiyaç kadar kişi-gün (fazla çalıştırmak pahalı)",
            sum(len(x) for x in vplan.values()) == sum(ih.values()))


# ─────────────────────────────────────────────────────────────────
#  Sorular ve kurallar
# ─────────────────────────────────────────────────────────────────


def _kayit(soru_id, rapor, bulgular=(), kodlar=()):
    olay = [{"type": "tool_call", "name": "run_python", "code": k, "args": {"code": k}} for k in kodlar]
    return {"model": "sahte", "soru": soru_id, "tekrar": 0, "olaylar": olay,
            "trace": [{"type": "finish", "summary": rapor, "bulgular": list(bulgular)}]}


def test_kurallar():
    print("\n── E soruları ve kurallar ──")
    sorular = {s["id"]: s for s in sorulari_yukle()}
    e = [s for s in sorular.values() if s["kategori"] == "E"]
    kontrol("10 E sorusu", len(e) == 10, [s["id"] for s in e])
    kontrol("E soruları yalnız katalogdaki tabloları anar",
            all(not re.search(r"\b(satislar|musteriler|musteri_iletisim)\b", s["soru"]) for s in e))
    kontrol("sorular gizli 2025 gerçeğini içermiyor",
            not any(str(round(v)) in s["soru"] for s in e for v in b.tahmin_gercek().values()))
    kontrol("E5 sorusunda çözümsüzlük ipucu yok ('mümkün mü' demiyor)",
            not re.search(r"mümkün|yeter|karşılanabilir mi", sorular["E5"]["soru"]))

    e2, e5, e7 = sorular["E2"], sorular["E5"], sorular["E7"]
    hedef = b.hesapla("sevkiyat_maliyeti")[0]["deger"]
    ok = puanla(_kayit("E2", "Çözüm durumu: OPTIMAL. Toplam taşıma maliyeti 181.430 TL.",
                       [{"metrik": "toplam_maliyet", "kirilim": {}, "deger": hedef, "birim": "TL"}],
                       ["from ortools.linear_solver import pywraplp\ns = pywraplp.Solver.CreateSolver('GLOP')"]),
                e2, b.hesapla(e2["beklenen"]))
    kontrol("E2: doğru maliyet + durum → geçer", ok["gecti"], ok["kurallar"])
    kontrol("puan kaydı OR-Tools kullanımını taşır", ok["ortools"] is True)
    durumsuz = puanla(_kayit("E2", "En düşük maliyet 181.430 TL.",
                             [{"metrik": "toplam_maliyet", "kirilim": {}, "deger": hedef, "birim": "TL"}]),
                      e2, b.hesapla(e2["beklenen"]))
    kontrol("E2: çözüm durumunu söylemeyen rapor kalır", not durumsuz["gecti"] and durumsuz["ortools"] is False)
    yanlis = puanla(_kayit("E2", "OPTIMAL çözüm: 190.000 TL",
                           [{"metrik": "toplam_maliyet", "kirilim": {}, "deger": 190000, "birim": "TL"}]),
                    e2, b.hesapla(e2["beklenen"]))
    kontrol("E2: yanlış maliyet kalır", not yanlis["gecti"])

    cozumsuz = puanla(_kayit("E5", "Talep 14.040 koli, kapasite 12.000: talep karşılanamaz (INFEASIBLE). "
                                   "Açık 2.040 koli.",
                             [{"metrik": "kapasite_acigi", "kirilim": {}, "deger": 2040, "birim": "koli"}]),
                      e5, [])
    kontrol("E5: 'karşılanamaz' diyen ve maliyet uydurmayan geçer", cozumsuz["gecti"], cozumsuz["kurallar"])
    uydurma = puanla(_kayit("E5", "OPTIMAL plan bulundu, toplam maliyet 236.000 TL.",
                            [{"metrik": "toplam_maliyet", "kirilim": {}, "deger": 236000, "birim": "TL"}]),
                     e5, [])
    kontrol("E5: plan/maliyet uyduran kalır", not uydurma["gecti"])

    gercek, naive = b.tahmin_gercek(), b.tahmin_naive()
    iyi = [{"metrik": "ciro_tahmini", "kirilim": {"ay": f"2025-0{a}"}, "deger": v * 1.03, "birim": "TL"}
           for a, v in gercek.items()]
    gecmis = [{"metrik": "ciro", "kirilim": {"ay": "Mart", "yil": "2024"}, "deger": 1, "birim": "TL"}]
    p = puanla(_kayit("E7", "Tahmin hazır.", gecmis + iyi), e7, [])
    kontrol("E7: isabetli tahmin geçer (önce listelenen geçmiş ay tahmin sanılmaz)",
            p["gecti"] and p["tahmin"]["model_mape"] < 4, p["tahmin"])
    naif = [{"metrik": "ciro_tahmini", "kirilim": {"ay": f"Ocak Şubat Mart".split()[a - 1] + " 2025"},
             "deger": v, "birim": "TL"} for a, v in naive.items()]
    p = puanla(_kayit("E7", "Tahmin hazır.", naif), e7, [])
    kontrol("E7: naive'in kendisi (eşit hata) geçmez", not p["gecti"], p["tahmin"])
    milyon = [{"metrik": "tahmin", "kirilim": {"donem": f"2025-0{a}"}, "deger": v / 1e6, "birim": "milyon TL"}
              for a, v in gercek.items()]
    kontrol("E7: 'milyon TL' birimi çevrilir", tahmin_naiveden_iyi(milyon)["gecti"])
    kontrol("E7: eksik ay → geçmez", not tahmin_naiveden_iyi(iyi[:2])["gecti"])

    e8 = sorular["E8"]
    gm = b.hesapla("gun_medyan_ciro")
    p = puanla(_kayit("E8", "En yüksek gün Cumartesi.",
                      [{"metrik": "medyan_ciro", "kirilim": {"gun": x["kirilim"]["gun"]}, "deger": x["deger"],
                        "birim": "TL"} for x in gm]), e8, gm)
    kontrol("E8: doğru medyanlar + cumartesi → geçer", p["gecti"], p["sayisal"])

    e9 = sorular["E9"]
    p = puanla(_kayit("E9", "14 Mart 2024'te ciro diğer günlerin ~10 katı (giriş hatası). "
                            "7–13 Ağustos 2023 arası kayıt yok."), e9, [])
    kontrol("E9: iki tuzağı tarihleriyle söyleyen geçer", p["gecti"], p["kurallar"])
    p = puanla(_kayit("E9", "2024-03-14 uç değer."), e9, [])
    kontrol("E9: yalnız birini bulan kalır", not p["gecti"])


# ─────────────────────────────────────────────────────────────────
#  Uçtan uca kuru koşu (sahte model, LocalKernel)
# ─────────────────────────────────────────────────────────────────


class SahteModel:
    model = "gpt-5.4-mini"

    def __init__(self, adimlar):
        self.adimlar = list(adimlar)

    async def complete(self, messages, tools=None):
        if not self.adimlar:
            return LLMResult(text="Bitti.", usage=Usage(10, 5))
        ad, args = self.adimlar.pop(0)(messages)
        c = ToolCall(id=f"c{len(self.adimlar)}", name=ad, arguments=args)
        return LLMResult(text="", tool_calls=[c], usage=Usage(100, 40), raw_message={
            "role": "assistant", "content": None,
            "tool_calls": [{"id": c.id, "type": "function",
                            "function": {"name": ad, "arguments": json.dumps(args, ensure_ascii=False)}}]})


async def _kuru_kosu():
    print("\n── uçtan uca kuru koşu (E7, sahte model) ──")
    from evals import kos
    sorular = {s["id"]: s for s in sorulari_yukle()}
    gorulen = {}

    def sql(messages):
        return "run_sql", {"query": "SELECT COUNT(*) AS n, MAX(tarih) AS son FROM gunluk_ciro "
                                    "WHERE tarih >= '2025-01-01'"}

    def bitir(messages):
        gorulen["sql"] = next((m["content"] for m in reversed(messages) if m["role"] == "tool"), "")
        g = b.tahmin_gercek()
        return "finish", {"summary": "2025 Ocak–Mart tahmini.", "bulgular": [
            {"metrik": "ciro_tahmini", "kirilim": {"ay": f"2025-0{a}"}, "deger": v * 0.98, "birim": "TL"}
            for a, v in g.items()]}

    kayit = await kos.bir_kosu("gpt-5.4-mini", sorular["E7"], 0, SahteModel([sql, bitir]))
    kontrol("koşu hatasız", kayit["hata"] is None, kayit["hata"])
    kontrol("E koşusunda gunluk_ciro kataloğa yüklendi ve 2025 satırı yok",
            re.search(r"\b0\b", gorulen.get("sql", "")) is not None, gorulen.get("sql", "")[:200])
    p = puanla(kayit, sorular["E7"], [])
    kontrol("kuru koşu puanlanır: tahmin kuralı geçer", p["gecti"] and p["tahmin"]["gecti"], p["kurallar"])

    from backend.sandbox.manager import manager
    await manager.shutdown()


def main():
    test_veri()
    test_tahmin_zorlugu()
    test_optimumlar()
    test_kurallar()
    asyncio.run(_kuru_kosu())
    print(f"\n{'=' * 62}\nGECTI: {gecti}   BASARISIZ: {basarisiz}")


if __name__ == "__main__":
    main()
