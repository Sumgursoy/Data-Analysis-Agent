"""Erişim benchmark'ı (RAG R3) — LLM YOK, sadece "kütüphaneci" sınanır.

    python -m evals.erisim --kosu-adi 2026-12-17-erisim
    python -m evals.erisim --kosu-adi deneme --gomuculer bge-m3     # ücretsiz

Soru seti evals/erisim_seti.yaml; belgeler backend/ingest/ornek_belgeler.
Her ayar kombinasyonu için kütüphane sıfırdan kurulur ve 21 sorgu sorulur:

    gömücü   : bge-m3 (yerel) | openai-small (ücretli)
    parçalama: bolum | cumle
    yöntem   : dense | bm25 | hibrit
    önek     : 4 | 5   (BM25'in Türkçe kök kesmesi; dense'i etkilemez)

Tekrarlar elenir: dense öneke bakmaz; bm25 gömücüye bakmaz.

Metrikler (cevabı belgede OLAN sorular üzerinden):
    recall@k   : altın cümlelerin yüzde kaçı ilk k parçada
    tam@5      : TÜM altın cümleler ilk 5'te mi (çoklu sorular için kritik)
    MRR        : ilk doğru parçanın sırasının tersi (1. → 1, 2. → 0,5 …)
    nDCG@5     : doğru parçalar ne kadar üstte (sıra ağırlıklı)
    P@3        : ilk 3 parçanın kaçı doğru — DİKKAT: tek altın cümleli
                 soruda üst sınır 1/3; parçalama stratejileri arasında
                 doğrudan kıyaslanmaz.
Cevapsız sorular (belgede yok): yalnız dense skorlarıyla — "bir eşikle
'bulamadım' denebilir mi?" sorusu. Skor ölçeği yöntemler arasında farklı
(kosinüs ~0-1, BM25 sınırsız, RRF sıra puanı) — bu yüzden sadece dense.

Çıktılar (evals/sonuclar/<kosu-adi>/): erisim.json (sorgu bazında ayrıntı)
ve ERISIM.md (tablolar).
"""

from __future__ import annotations

import argparse
import json
import math
import os
import shutil
import statistics
import sys
import time
from datetime import date
from pathlib import Path

KOK = Path(__file__).resolve().parent.parent
EVAL_DIR = Path(__file__).resolve().parent
os.environ.setdefault("STORAGE_DIR", str(EVAL_DIR / ".storage"))
sys.path.insert(0, str(KOK))

import yaml  # noqa: E402

from backend import config  # noqa: E402
from backend.rag.parcala import Parca, klasoru_parcala  # noqa: E402

SET_YOLU = EVAL_DIR / "erisim_seti.yaml"
SONUC_DIR = EVAL_DIR / "sonuclar"
K = 5

# 1 MİLYON token başına USD. Kaynak: OpenRouter embedding model listesi
# (GET /api/v1/embeddings/models), 2026-12-17. Yerel model: 0.
FIYAT = {"openai-small": 0.02, "bge-m3": 0.0}


# ─────────────────────────────────────────────────────────────────
#  Saf metrik fonksiyonları (tests/test_erisim_seti.py sınar)
# ─────────────────────────────────────────────────────────────────

def kapsanan(parca_govde: str, parca_belge: str, altin: list[dict]) -> set[int]:
    """Bu parça hangi altın cümleleri (indeks) içeriyor?"""
    return {i for i, a in enumerate(altin)
            if a["belge"] == parca_belge and a["cumle"] in parca_govde}


def sorgu_metrikleri(sonuc_kapsamlari: list[set[int]], n_altin: int,
                     n_ilgili_parca: int) -> dict:
    """sonuc_kapsamlari: sıralı sonuç listesinde her parçanın kapsadığı altın indeksleri."""
    def recall(k):
        bulunan = set().union(*sonuc_kapsamlari[:k]) if sonuc_kapsamlari[:k] else set()
        return len(bulunan) / n_altin

    ilk = next((i for i, s in enumerate(sonuc_kapsamlari) if s), None)
    dcg = sum(1 / math.log2(i + 2) for i, s in enumerate(sonuc_kapsamlari[:K]) if s)
    idcg = sum(1 / math.log2(i + 2) for i in range(min(n_ilgili_parca, K)))
    return {
        "recall@1": recall(1), "recall@3": recall(3), "recall@5": recall(5),
        "tam@5": float(recall(5) == 1.0),
        "mrr": 1 / (ilk + 1) if ilk is not None else 0.0,
        "ndcg@5": dcg / idcg if idcg else 0.0,
        "p@3": sum(1 for s in sonuc_kapsamlari[:3] if s) / 3,
    }


def en_iyi_esik(cevapli: list[float], cevapsiz: list[float]) -> tuple[float, float]:
    """'top-1 skor ≥ eşik → bulundu' kuralının en iyi doğruluğu ve eşiği."""
    adaylar = sorted(set(cevapli + cevapsiz))
    en_iyi = (0.0, 0.0)
    for t in adaylar + [max(adaylar) + 1e-9]:
        dogru = sum(s >= t for s in cevapli) + sum(s < t for s in cevapsiz)
        oran = dogru / (len(cevapli) + len(cevapsiz))
        if oran > en_iyi[0]:
            en_iyi = (oran, t)
    return en_iyi


# ─────────────────────────────────────────────────────────────────
#  Koşu
# ─────────────────────────────────────────────────────────────────

class Onbellekli:
    """Aynı metni ikinci kez kodlama: önek 4/5 koleksiyonları aynı dense vektörü kullanır."""

    def __init__(self, ic):
        self.ic, self.ad, self.boyut = ic, ic.ad, ic.boyut
        self._b: dict[str, list[float]] = {}
        self._s: dict[str, list[float]] = {}
        self.sorgu_sn: list[float] = []

    @property
    def token(self):
        return self.ic.token

    def belgeler(self, metinler):
        eksik = [m for m in dict.fromkeys(metinler) if m not in self._b]
        if eksik:
            for m, v in zip(eksik, self.ic.belgeler(eksik)):
                self._b[m] = v
        return [self._b[m] for m in metinler]

    def sorgu(self, metin):
        if metin not in self._s:
            t = time.perf_counter()
            self._s[metin] = self.ic.sorgu(metin)
            self.sorgu_sn.append(time.perf_counter() - t)
        return self._s[metin]


def ayarlar(gomuculer: list[str]) -> list[dict]:
    out = []
    for strateji in ("bolum", "cumle"):
        for g in gomuculer:
            out.append({"gomucu": g, "strateji": strateji, "yontem": "dense", "onek": None})
            for onek in (4, 5):
                out.append({"gomucu": g, "strateji": strateji, "yontem": "hibrit", "onek": onek})
        for onek in (4, 5):
            out.append({"gomucu": None, "strateji": strateji, "yontem": "bm25", "onek": onek})
    return out


def ayar_adi(a: dict) -> str:
    parcalar = [a["gomucu"] or "—", a["strateji"], a["yontem"]]
    if a["onek"]:
        parcalar.append(f"önek {a['onek']}")
    return " · ".join(parcalar)


def kos(gomucu_adlari: list[str], kosu_adi: str) -> dict:
    from backend.rag.depo import Depo, koleksiyon_adi
    from backend.rag.gomme import gomucu_kur

    sorular = yaml.safe_load(SET_YOLU.read_text(encoding="utf-8"))
    parcalar = {s: klasoru_parcala(config.ORNEK_BELGE_DIR, s) for s in ("bolum", "cumle")}

    gomuculer = {}
    for ad in gomucu_adlari:
        t = time.perf_counter()
        gomuculer[ad] = Onbellekli(gomucu_kur(ad))
        print(f"gömücü hazır: {ad} ({time.perf_counter() - t:.1f} sn)")

    klasor = EVAL_DIR / ".storage" / "rag_bench"
    shutil.rmtree(klasor, ignore_errors=True)
    depo = Depo(path=klasor)
    kurulu: set[str] = set()

    def koleksiyon(strateji, g_ad, onek):
        # bm25 gömücüye bakmaz ama koleksiyon dense vektör de ister → ilk gömücüyü kullan.
        g_ad = g_ad or gomucu_adlari[0]
        ad = koleksiyon_adi(g_ad, strateji, onek or 4)
        if ad not in kurulu:
            depo.kur(ad, parcalar[strateji], gomuculer[g_ad], onek=onek or 4)
            kurulu.add(ad)
        return ad

    sonuclar = []
    for a in ayarlar(gomucu_adlari):
        ps: list[Parca] = parcalar[a["strateji"]]
        kol = koleksiyon(a["strateji"], a["gomucu"], a["onek"])
        g = gomuculer.get(a["gomucu"])
        # Sorgu vektörlerini ÖNCEDEN hazırla: süre ölçümü yalnız aramayı kapsasın.
        # (Yoksa her gömücünün ilk ayarı kodlama süresini öder, sonrakiler
        # önbellekten alır — sütun ayarı değil sırayı ölçer.)
        if g is not None:
            for q in sorular:
                g.sorgu(q["sorgu"])
        sorgu_kayitlari = []
        sureler = []
        for q in sorular:
            for filtreli in ([True, False] if q.get("yil") else [True]):
                t = time.perf_counter()
                r = depo.ara(kol, q["sorgu"], g, k=K, yontem=a["yontem"],
                             yil=q.get("yil") if filtreli else None)
                sureler.append(time.perf_counter() - t)
                kapsam = [kapsanan(x.govde, x.belge, q["altin"]) for x in r]
                n_ilgili = sum(1 for p in ps if kapsanan(p.govde, p.belge, q["altin"]))
                kayit = {
                    "id": q["id"], "tur": q["tur"], "filtreli": filtreli,
                    "sonuc": [{"bolum": x.bolum, "belge": x.belge, "skor": round(x.skor, 4),
                               "altin": sorted(k)} for x, k in zip(r, kapsam)],
                }
                if q["altin"]:
                    kayit["metrik"] = sorgu_metrikleri(kapsam, len(q["altin"]), n_ilgili)
                sorgu_kayitlari.append(kayit)
        sonuclar.append({**a, "ad": ayar_adi(a), "sorgular": sorgu_kayitlari,
                         "ort_sure_ms": 1000 * statistics.mean(sureler)})
        print(f"  ✓ {ayar_adi(a)}")
    depo.kapat()

    return {
        "kosu_adi": kosu_adi, "tarih": date.today().isoformat(), "k": K,
        "parca_sayisi": {s: len(p) for s, p in parcalar.items()},
        "soru_sayisi": len(sorular),
        "gomuculer": {
            ad: {"token": g.token,
                 "maliyet_usd": g.token * FIYAT.get(ad, 0) / 1_000_000,
                 "sorgu_kodlama_ms": 1000 * statistics.mean(g.sorgu_sn) if g.sorgu_sn else None}
            for ad, g in gomuculer.items()
        },
        "ayarlar": sonuclar,
    }


# ─────────────────────────────────────────────────────────────────
#  Özet + rapor
# ─────────────────────────────────────────────────────────────────

METRIKLER = ["recall@1", "recall@3", "recall@5", "tam@5", "mrr", "ndcg@5", "p@3"]


def ozetle(ayar: dict) -> dict:
    """Filtreli (asıl) koşulardan, cevabı olan sorular üzerinden ortalama."""
    m = [s["metrik"] for s in ayar["sorgular"] if s["filtreli"] and "metrik" in s]
    out = {k: statistics.mean(x[k] for x in m) for k in METRIKLER}
    for tur in ("kolay", "esanlamli", "yil", "coklu"):
        t = [s["metrik"]["recall@3"] for s in ayar["sorgular"]
             if s["filtreli"] and s["tur"] == tur and "metrik" in s]
        out[f"r3_{tur}"] = statistics.mean(t) if t else None
    return out


def yuzde(x):
    return "–" if x is None else f"%{x * 100:.0f}"


def rapor_md(veri: dict) -> str:
    satirlar = [
        f"# Erişim benchmark'ı — {veri['kosu_adi']} ({veri['tarih']})",
        "",
        f"LLM yok; yalnız arama sınanır. {veri['soru_sayisi']} sorgu "
        f"(`evals/erisim_seti.yaml`), k={veri['k']}. Parça sayısı: "
        f"bölüm {veri['parca_sayisi']['bolum']}, cümle {veri['parca_sayisi']['cumle']}. "
        "Metrikler cevabı belgede olan sorular üzerinden; yıl soruları geçerlilik filtresiyle.",
        "",
        "## Ana tablo (recall@3'e göre sıralı)",
        "",
        "| Ayar | recall@1 | recall@3 | recall@5 | tam@5 | MRR | nDCG@5 | P@3 | arama ms |",
        "|---|---:|---:|---:|---:|---:|---:|---:|---:|",
    ]
    ozetler = [(a, ozetle(a)) for a in veri["ayarlar"]]
    ozetler.sort(key=lambda x: (-x[1]["recall@3"], -x[1]["mrr"]))
    for a, o in ozetler:
        satirlar.append(
            f"| {a['ad']} | {yuzde(o['recall@1'])} | {yuzde(o['recall@3'])} | "
            f"{yuzde(o['recall@5'])} | {yuzde(o['tam@5'])} | {o['mrr']:.2f} | "
            f"{o['ndcg@5']:.2f} | {yuzde(o['p@3'])} | {a['ort_sure_ms']:.0f} |")

    satirlar += ["", "## Soru türüne göre recall@3", "",
                 "| Ayar | kolay | eş anlamlı | yıl | çoklu |", "|---|---:|---:|---:|---:|"]
    for a, o in ozetler:
        satirlar.append(f"| {a['ad']} | {yuzde(o['r3_kolay'])} | {yuzde(o['r3_esanlamli'])} | "
                        f"{yuzde(o['r3_yil'])} | {yuzde(o['r3_coklu'])} |")

    satirlar += ["", "## Yıl filtresinin etkisi (yıl soruları, recall@1)", "",
                 "| Ayar | filtresiz | filtreli |", "|---|---:|---:|"]
    for a, _ in ozetler:
        def r1(f):
            x = [s["metrik"]["recall@1"] for s in a["sorgular"]
                 if s["tur"] == "yil" and s["filtreli"] == f and "metrik" in s]
            return statistics.mean(x) if x else None
        satirlar.append(f"| {a['ad']} | {yuzde(r1(False))} | {yuzde(r1(True))} |")

    satirlar += ["", "## Cevapsız sorular: eşikle 'bulamadım' denebilir mi? (dense, top-1 skor)", "",
                 "| Ayar | cevaplı top-1 (min / medyan) | cevapsız top-1 (max) | "
                 "cevapsızdan düşük skorlu cevaplı soru | en iyi eşik doğruluğu |",
                 "|---|---|---|---:|---:|"]
    for a, _ in ozetler:
        if a["yontem"] != "dense":
            continue
        ilk = {s["id"]: (s["sonuc"][0]["skor"] if s["sonuc"] else 0.0, "metrik" in s)
               for s in a["sorgular"] if s["filtreli"]}
        cevapli = [v for v, c in ilk.values() if c]
        cevapsiz = [v for v, c in ilk.values() if not c]
        dogruluk, esik = en_iyi_esik(cevapli, cevapsiz)
        satirlar.append(
            f"| {a['ad']} | {min(cevapli):.3f} / {statistics.median(cevapli):.3f} | "
            f"{max(cevapsiz):.3f} | {sum(v < max(cevapsiz) for v in cevapli)} / {len(cevapli)} | "
            f"{yuzde(dogruluk)} (eşik {esik:.3f}) |")

    satirlar += ["", "## Gömücü maliyeti", "", "| Gömücü | token | maliyet | sorgu kodlama |",
                 "|---|---:|---:|---:|"]
    for ad, g in veri["gomuculer"].items():
        ms = f"{g['sorgu_kodlama_ms']:.0f} ms" if g["sorgu_kodlama_ms"] else "–"
        satirlar.append(f"| {ad} | {g['token']:,} | {g['maliyet_usd']:.6f} $ | {ms} |")
    satirlar += ["", "Fiyat: 1M token başına USD, OpenRouter embedding listesi (2026-12-17). "
                 "bge-m3 yerelde koşar: para yok, metin makineden çıkmaz.",
                 "", "**Sınırlar:** 21 sorgu (18 cevaplı, 3 cevapsız) küçük bir örnek; "
                 "türlere göre kırılımda 2-7 sorgu düşüyor → tek sorgu ±%15-50 oynatır. "
                 "Belgeler ve sorular aynı kişi tarafından yazıldı."]
    return "\n".join(satirlar) + "\n"


def main():
    p = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    p.add_argument("--kosu-adi", required=True)
    p.add_argument("--gomuculer", default="bge-m3,openai-small")
    a = p.parse_args()
    veri = kos(a.gomuculer.split(","), a.kosu_adi)
    hedef = SONUC_DIR / a.kosu_adi
    hedef.mkdir(parents=True, exist_ok=True)
    (hedef / "erisim.json").write_text(json.dumps(veri, ensure_ascii=False, indent=1),
                                       encoding="utf-8")
    md = rapor_md(veri)
    (hedef / "ERISIM.md").write_text(md, encoding="utf-8")
    print("\n" + md)
    print(f"Yazıldı: {hedef}")


if __name__ == "__main__":
    main()
