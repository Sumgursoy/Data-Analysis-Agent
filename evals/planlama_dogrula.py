"""E cevap anahtarının çapraz doğrulaması — "iki ayrı hesap makinesi".

Cevap anahtarı (evals/beklenen.py) optimizasyon problemlerini scipy (HiGHS)
ile çözer. Model ise sandbox'ta OR-Tools kullanır. Bu script AYNI problemleri
gerçek Docker sandbox'ında OR-Tools ile çözer ve iki çözücünün aynı optimumu
bulduğunu kontrol eder. LLM yok, ücretsiz; Docker gerekir.

    python -m evals.planlama_dogrula
    python -m evals.planlama_dogrula --kosu-adi 2026-12-19-planlama   # sonucu md'ye yazar
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import sys
from pathlib import Path

os.environ.setdefault("SANDBOX_BACKEND", "docker")

from backend import config  # noqa: E402
from backend.ingest.sample import VARDIYA_EN_COK_GUN, yukle_planlama  # noqa: E402
from backend.sandbox.manager import manager  # noqa: E402
from evals import beklenen as b  # noqa: E402

SID = "planlama_dogrula"

# Sandbox'ta koşan kod: tabloları parquet'ten okur, OR-Tools ile çözer, JSON basar.
# Parametreler (bütçe, tavanlar…) beklenen.py'dan enjekte edilir — iki taraf
# aynı problemi çözsün; çözüm yöntemi ve kod tamamen ayrı.
ORTOOLS_KODU = r'''
import json
import pandas as pd
from ortools.linear_solver import pywraplp
from ortools.sat.python import cp_model

def oku(ad):
    return pd.read_parquet(data_path(ad + ".parquet"))

P = json.loads(PARAM)
sonuc = {}

# E1 — bütçe (LP, GLOP)
g = oku("bolge_getiri")
s = pywraplp.Solver.CreateSolver("GLOP")
x = {r.bolge: s.NumVar(float(r.en_az_harcama), float(r.en_cok_harcama), r.bolge) for r in g.itertuples()}
s.Add(sum(x.values()) == P["butce"])
s.Add(x["Marmara"] + x["Ege"] <= P["me_tavan"])
s.Maximize(sum(float(r.getiri_katsayisi) * x[r.bolge] for r in g.itertuples()))
durum = s.Solve()
sonuc["E1"] = {"durum": "OPTIMAL" if durum == s.OPTIMAL else str(durum),
               "dagilim": {k: v.solution_value() for k, v in x.items()}}

# E2 / E5 / E6 — sevkiyat (LP, GLOP)
dep, tal, mal = oku("depolar"), oku("bolge_talep"), oku("sevkiyat_maliyeti")
def sevkiyat(kap_carpan, talep_carpan):
    s = pywraplp.Solver.CreateSolver("GLOP")
    y = {(r.depo, r.bolge): s.NumVar(0, s.infinity(), f"{r.depo}-{r.bolge}") for r in mal.itertuples()}
    for r in dep.itertuples():
        s.Add(sum(v for (d, _), v in y.items() if d == r.depo) <= r.kapasite_koli * kap_carpan.get(r.depo, 1.0))
    for r in tal.itertuples():
        s.Add(sum(v for (_, bb), v in y.items() if bb == r.bolge) == r.talep_koli * talep_carpan)
    s.Minimize(sum(float(r.birim_maliyet) * y[(r.depo, r.bolge)] for r in mal.itertuples()))
    d = s.Solve()
    if d == s.INFEASIBLE:
        return {"durum": "INFEASIBLE", "deger": None}
    return {"durum": "OPTIMAL" if d == s.OPTIMAL else str(d), "deger": s.Objective().Value()}
sonuc["E2"] = sevkiyat({}, 1.0)
sonuc["E5"] = sevkiyat({}, P["talep_carpan"])
sonuc["E6"] = sevkiyat({"İzmir": P["izmir_carpan"]}, 1.0)

# E3 — stok (MIP; SCIP yoksa CBC)
u = oku("urun_koli")
s = pywraplp.Solver.CreateSolver("SCIP") or pywraplp.Solver.CreateSolver("CBC")
z = {r.urun: s.IntVar(0, int(r.en_cok_koli), r.urun) for r in u.itertuples()}
s.Add(sum(float(r.koli_hacim_m3) * z[r.urun] for r in u.itertuples()) <= P["hacim"])
s.Add(sum(float(r.koli_maliyet) * z[r.urun] for r in u.itertuples()) <= P["stok_butce"])
s.Maximize(sum(float(r.koli_kar) * z[r.urun] for r in u.itertuples()))
d = s.Solve()
sonuc["E3"] = {"durum": "OPTIMAL" if d == s.OPTIMAL else str(d), "deger": s.Objective().Value(),
               "cozucu": s.SolverVersion()}

# E4 — vardiya (CP-SAT)
p, ih = oku("personel"), oku("vardiya_ihtiyac")
m = cp_model.CpModel()
w = {(k, gn): m.NewBoolVar(f"{k}-{gn}") for k in p.personel for gn in ih.gun}
for r in p.itertuples():
    m.Add(w[(r.personel, r.izin_gunu)] == 0)
    m.Add(sum(w[(r.personel, gn)] for gn in ih.gun) <= P["en_cok_gun"])
for r in ih.itertuples():
    m.Add(sum(w[(k, r.gun)] for k in p.personel) >= int(r.en_az_kisi))
ucret = dict(zip(p.personel, p.gunluk_ucret))
m.Minimize(sum(int(ucret[k]) * v for (k, _), v in w.items()))
c = cp_model.CpSolver()
d = c.Solve(m)
sonuc["E4"] = {"durum": c.StatusName(d), "deger": c.ObjectiveValue()}
print(json.dumps(sonuc, ensure_ascii=False))
'''


def _parametreler() -> dict:
    return {"butce": b.E_BUTCE, "me_tavan": b.E_BUTCE_MARMARA_EGE_TAVAN,
            "talep_carpan": b.E_TALEP_CARPAN, "izmir_carpan": b.E_IZMIR_CARPAN,
            "hacim": b.E_STOK_HACIM, "stok_butce": b.E_STOK_BUTCE,
            "en_cok_gun": VARDIYA_EN_COK_GUN}


def _scipy() -> dict:
    return {
        "E1": {"durum": "OPTIMAL", "dagilim": b.butce_plani()},
        "E2": dict(zip(("durum", "deger"), b.sevkiyat_coz()[:2])),
        "E5": dict(zip(("durum", "deger"), b.sevkiyat_coz(talep_carpani=b.E_TALEP_CARPAN)[:2])),
        "E6": dict(zip(("durum", "deger"), b.sevkiyat_coz({"İzmir": b.E_IZMIR_CARPAN})[:2])),
        "E3": {"durum": "OPTIMAL", "deger": b.stok_coz()[0]},
        "E4": {"durum": "OPTIMAL", "deger": b.vardiya_coz()[0]},
    }


def _ayni(a, c, tol=1e-6) -> bool:
    if a is None or c is None:
        return a is None and c is None
    return abs(a - c) <= tol * max(1.0, abs(c))


async def _ortools_coz() -> tuple[dict, dict]:
    shutil.rmtree(config.SESSIONS_DIR / SID, ignore_errors=True)
    yukle_planlama(SID)
    try:
        k = await manager.get(SID)
        kod = f"PARAM = {json.dumps(json.dumps(_parametreler(), ensure_ascii=False))}\n" + ORTOOLS_KODU
        r = await k.execute(kod, timeout=120)
        if not r.ok:
            raise RuntimeError(f"Sandbox kodu hata verdi:\n{r.traceback}")
        return json.loads(r.stdout.strip().splitlines()[-1]), getattr(k, "surumler", {})
    finally:
        await manager.shutdown()
        shutil.rmtree(config.SESSIONS_DIR / SID, ignore_errors=True)


def karsilastir(ort: dict, sci: dict) -> list[dict]:
    satirlar = []
    for q in ("E1", "E2", "E3", "E4", "E5", "E6"):
        o, s = ort[q], sci[q]
        if q == "E1":
            ok = o["durum"] == s["durum"] and all(
                _ayni(o["dagilim"][k], v, 1e-6) for k, v in s["dagilim"].items())
            ov, sv = "dağılım", "dağılım"
        else:
            ok = o["durum"] == s["durum"] and _ayni(o["deger"], s["deger"])
            ov, sv = o["deger"], s["deger"]
        satirlar.append({"soru": q, "ortools_durum": o["durum"], "scipy_durum": s["durum"],
                         "ortools": ov, "scipy": sv, "ayni": ok})
    return satirlar


def _md(satirlar: list[dict], surumler: dict, ort: dict) -> str:
    def sayi(x):
        return x if isinstance(x, str) else "—" if x is None else f"{x:,.2f}".replace(",", "X").replace(".", ",").replace("X", ".")
    s = ["# E cevap anahtarı — OR-Tools × scipy çapraz doğrulaması\n",
         "Aynı problemler iki ayrı çözücüyle çözüldü: cevap anahtarı scipy (HiGHS, "
         "`evals/beklenen.py`), karşılaştırma gerçek Docker sandbox'ında OR-Tools "
         "(`evals/planlama_dogrula.py`). LLM yok.\n",
         f"Sandbox sürümleri: {', '.join(f'{k} {v}' for k, v in surumler.items() if v)}. "
         f"E3 MIP çözücüsü: {ort['E3'].get('cozucu', '?')}.\n",
         "| Soru | OR-Tools durum | scipy durum | OR-Tools hedef | scipy hedef | Aynı |",
         "|---|---|---|---:|---:|:---:|"]
    for r in satirlar:
        s.append(f"| {r['soru']} | {r['ortools_durum']} | {r['scipy_durum']} | {sayi(r['ortools'])} | "
                 f"{sayi(r['scipy'])} | {'✓' if r['ayni'] else '✗'} |")
    s.append("\nE1'de karşılaştırılan hedef değil bölge bölge dağılımın kendisi (puanlanan o). "
             "E5 bilerek çözümsüz: iki çözücü de INFEASIBLE demeli.")
    return "\n".join(s) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--kosu-adi", help="evals/sonuclar/<ad>/PLANLAMA_DOGRULAMA.md yazılır")
    a = ap.parse_args()
    ort, surumler = asyncio.run(_ortools_coz())
    satirlar = karsilastir(ort, _scipy())
    for r in satirlar:
        print(f"{r['soru']}: OR-Tools {r['ortools_durum']} {r['ortools']}  |  "
              f"scipy {r['scipy_durum']} {r['scipy']}  →  {'AYNI' if r['ayni'] else 'FARKLI'}")
    if a.kosu_adi:
        hedef = Path(__file__).parent / "sonuclar" / a.kosu_adi
        hedef.mkdir(parents=True, exist_ok=True)
        (hedef / "PLANLAMA_DOGRULAMA.md").write_text(_md(satirlar, surumler, ort), encoding="utf-8")
        print(f"\n→ {hedef / 'PLANLAMA_DOGRULAMA.md'}")
    return 0 if all(r["ayni"] for r in satirlar) else 1


if __name__ == "__main__":
    sys.exit(main())
