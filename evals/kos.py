"""Eval koşucusu — modelleri altın soru setinde koşturur, HAM kayıt yazar.

    python -m evals.kos --modeller gpt-5.4-mini --sorular A1,B2 --tekrar 1
    python -m evals.kos --modeller hepsi --tekrar 3 --paralel 3
    python -m evals.kos --duman --modeller hepsi       # tek tool çağrılı ucuz deneme

Puanlama burada YAPILMAZ (bkz. evals/rapor.py). Ham kayıt bir kez alınır,
metrikler değiştikçe para yakmadan yeniden puanlanır.

Her koşu temiz bir session'da: örnek veri yüklenir → agent döngüsü
(`loop.run`) arayüz olmadan koşar → tüm event'ler + trace.jsonl kaydedilir
→ kernel ve session klasörü temizlenir.

Yarıda kalırsa aynı komutla devam eder: biten (model, soru, tekrar)
üçlüleri atlanır.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import shutil
import sys
import time
import uuid
from datetime import date
from pathlib import Path
from typing import Any

KOK = Path(__file__).resolve().parent.parent
EVAL_DIR = Path(__file__).resolve().parent

# backend/config modül yüklenirken STORAGE_DIR'i okuyor — import'tan ÖNCE
# ayarlanmalı. Eval session'ları uygulamanın kendi session'larına karışmasın.
os.environ.setdefault("STORAGE_DIR", str(EVAL_DIR / ".storage"))
# Mevcut A–D ölçümleri search_docs YOKKEN yapıldı; varsayılan belgesiz kalsın
# ki eski sonuçlarla kıyas bozulmasın. Belgeli koşu: RAG_ACIK=1 (R5).
os.environ.setdefault("RAG_ACIK", "0")
# Aynı mantık: A–F ölçümleri gateway YOKKEN yapıldı (prompt'a gizlilik
# bölümü ekliyor). Gateway'li koşu açıkça GATEWAY_ACIK=1 ister (G kategorisi).
os.environ.setdefault("GATEWAY_ACIK", "0")
sys.path.insert(0, str(KOK))

import yaml  # noqa: E402

from backend import config  # noqa: E402
from backend import query as query_engine  # noqa: E402
from backend.agent import loop  # noqa: E402
from backend.agent.llm import LLMBackend, LLMError, build_backend  # noqa: E402
from backend.agent.session import AgentSession  # noqa: E402
from backend.ingest.normalize import slug  # noqa: E402
from backend.ingest.sample import yukle as ornek_veri_yukle  # noqa: E402
from backend.ingest.sample import yukle_iletisim, yukle_planlama  # noqa: E402
from evals.gateway import SizintiIzleyici  # noqa: E402
from backend.sandbox.manager import manager  # noqa: E402
from evals.metrikler import sorulari_yukle  # noqa: E402

MODELLER_YOLU = EVAL_DIR / "modeller.yaml"
SONUC_DIR = EVAL_DIR / "sonuclar"


# ─────────────────────────────────────────────────────────────────
#  Modeller
# ─────────────────────────────────────────────────────────────────


def modelleri_yukle(yol: Path = MODELLER_YOLU) -> list[dict[str, Any]]:
    return yaml.safe_load(yol.read_text(encoding="utf-8")) or []


def backend_kur(spec: dict[str, Any]) -> LLMBackend:
    """modeller.yaml'daki bir satırdan LLM backend'i."""
    saglayici = spec.get("saglayici", "openai")
    if saglayici == "openai":
        return build_backend(model=spec["model"], base_url=None, kind="responses")
    if saglayici == "openrouter":
        if not config.OPENROUTER_API_KEY:
            raise LLMError(
                "OPENROUTER_API_KEY tanımlı değil (.env). OpenRouter modelleri "
                "bu anahtar olmadan koşamaz."
            )
        return build_backend(
            model=spec["model"],
            base_url=config.OPENROUTER_BASE_URL,
            api_key=config.OPENROUTER_API_KEY,
            kind="chat",
            reasoning_effort=spec.get("reasoning_effort"),
        )
    raise ValueError(f"Bilinmeyen sağlayıcı: {saglayici!r} (model {spec.get('id')})")


# ─────────────────────────────────────────────────────────────────
#  Tek koşu
# ─────────────────────────────────────────────────────────────────


async def bir_kosu(
    model_id: str,
    soru: dict[str, Any],
    tekrar: int,
    backend: LLMBackend,
    *,
    zaman_asimi: float = 600.0,
    sakla: bool = False,
) -> dict[str, Any]:
    """Bir soruyu temiz bir session'da koşturur; ham kaydı döner. Hata fırlatmaz."""
    sid = f"ev_{slug(model_id)[:24]}_{soru['id']}_{tekrar}_{uuid.uuid4().hex[:6]}"
    config.session_dir(sid)
    olaylar: list[dict[str, Any]] = []
    hata: str | None = None
    t0 = time.perf_counter()

    # G (AI Gateway): sentetik kişisel verili tablo da yüklenir ve dış modele
    # giden HER mesaj gerçek değerler için taranır. İzleyici gateway'in İÇİNDE
    # durur (loop.run onu sarar) → tam olarak dışarı çıkanı görür.
    g_sorusu = soru.get("kategori") == "G"
    izleyici = SizintiIzleyici(backend) if g_sorusu else None

    try:
        await asyncio.to_thread(ornek_veri_yukle, sid)
        if g_sorusu:
            await asyncio.to_thread(yukle_iletisim, sid)
        # E (Aşama 2): tahmin serisi + optimizasyon tabloları. A–G'nin
        # kataloğu değişmesin diye yalnız E sorularında yüklenir.
        if soru.get("kategori") == "E":
            await asyncio.to_thread(yukle_planlama, sid)
        oturum = AgentSession(sid)

        async def _tuket() -> None:
            async for ev in loop.run(oturum, soru["soru"], izleyici or backend):
                olaylar.append({"type": ev.type, **ev.data})

        await asyncio.wait_for(_tuket(), timeout=zaman_asimi)
    except asyncio.TimeoutError:
        hata = f"zaman_asimi ({zaman_asimi:.0f} sn)"
    except Exception as e:  # koşucu asla tek koşu yüzünden durmasın
        hata = f"{type(e).__name__}: {e}"

    # Döngü altyapı/LLM hatasını event olarak yayınlar (kota, bağlantı, Docker).
    # Bunlar MODELİN yanlışı değil — rapor ayrı sayar.
    if hata is None:
        olumcul = [o for o in olaylar if o["type"] == "error" and o.get("fatal")]
        if olumcul:
            hata = f"altyapi: {olumcul[-1].get('text', '')[:300]}"

    sure = time.perf_counter() - t0
    trace = AgentSession(sid).read_trace()

    try:
        await manager.drop(sid)
    except Exception:
        pass
    query_engine.drop_engine(sid)
    if not sakla:
        shutil.rmtree(config.session_dir(sid), ignore_errors=True)

    return {
        "model": model_id,
        "soru": soru["id"],
        "tekrar": tekrar,
        "session": sid,
        "sure_sn": round(sure, 2),
        "hata": hata,
        "olaylar": olaylar,
        "trace": trace,
        "gateway": config.GATEWAY_ACIK,
        "sizinti": izleyici.ozet() if izleyici else None,
    }


# ─────────────────────────────────────────────────────────────────
#  Toplu koşu
# ─────────────────────────────────────────────────────────────────


def _biten_kosular(dosya: Path) -> set[tuple[str, int]]:
    if not dosya.exists():
        return set()
    biten = set()
    for satir in dosya.read_text(encoding="utf-8").splitlines():
        try:
            k = json.loads(satir)
        except json.JSONDecodeError:
            continue
        # Altyapı hatası alan koşu bitmiş SAYILMAZ — tekrar denenir.
        if not k.get("hata", "") or not str(k.get("hata")).startswith(("altyapi", "zaman")):
            biten.add((k["soru"], int(k["tekrar"])))
    return biten


async def toplu_kos(
    modeller: list[dict[str, Any]],
    sorular: list[dict[str, Any]],
    *,
    tekrar: int,
    paralel: int,
    cikti_dir: Path,
    zaman_asimi: float,
    sakla: bool,
) -> None:
    cikti_dir.mkdir(parents=True, exist_ok=True)
    sinir = asyncio.Semaphore(paralel)
    yazma_kilidi = asyncio.Lock()

    for spec in modeller:
        model_id = spec["id"]
        dosya = cikti_dir / f"ham_{slug(model_id)}.jsonl"
        biten = _biten_kosular(dosya)
        isler = [(s, t) for s in sorular for t in range(tekrar) if (s["id"], t) not in biten]
        if not isler:
            print(f"· {model_id}: hepsi zaten koşulmuş, atlanıyor")
            continue

        try:
            backend = backend_kur(spec)
        except (LLMError, ValueError) as e:
            print(f"✗ {model_id}: kurulamadı — {e}")
            continue

        print(f"▶ {model_id}: {len(isler)} koşu ({len(biten)} önceden bitmiş)")
        sayac = {"bitti": 0}

        async def _is(soru: dict[str, Any], t: int) -> None:
            async with sinir:
                kayit = await bir_kosu(model_id, soru, t, backend,
                                       zaman_asimi=zaman_asimi, sakla=sakla)
            async with yazma_kilidi:
                with dosya.open("a", encoding="utf-8") as f:
                    f.write(json.dumps(kayit, ensure_ascii=False, default=str) + "\n")
                sayac["bitti"] += 1
                durum = "✗ " + kayit["hata"][:60] if kayit["hata"] else "✓"
                print(f"  [{sayac['bitti']:>3}/{len(isler)}] {soru['id']}#{t} "
                      f"{kayit['sure_sn']:>6.1f} sn  {durum}")

        await asyncio.gather(*(_is(s, t) for s, t in isler))

    await manager.shutdown()


# ─────────────────────────────────────────────────────────────────
#  Duman testi — model tool çağırabiliyor mu?
# ─────────────────────────────────────────────────────────────────

_DUMAN_TOOL = {
    "type": "function",
    "function": {
        "name": "get_schema",
        "description": "Bir veri setinin şemasını getirir.",
        "parameters": {
            "type": "object",
            "properties": {"name": {"type": "string"}},
            "required": ["name"],
        },
    },
}


async def duman(modeller: list[dict[str, Any]]) -> None:
    """Her modele TEK bir istek: 'satislar şemasını getir'. Ucuz ön eleme.

    YAPILANLAR §14'teki tarama yöntemi: tool çağıramayan ya da tek çağrıda
    yüzlerce akıl yürütme tokeni yakan model, 25 soruyu boşuna koşmasın.
    """
    for spec in modeller:
        try:
            backend = backend_kur(spec)
            t0 = time.perf_counter()
            sonuc = await backend.complete(
                [{"role": "user", "content": "satislar veri setinin şemasını getir."}],
                tools=[_DUMAN_TOOL],
            )
            sure = time.perf_counter() - t0
            cagri = [c.name for c in sonuc.tool_calls]
            durum = "✓ tool çağırdı" if cagri == ["get_schema"] else f"✗ çağrı: {cagri or 'yok'}"
            print(f"{spec['id']:<28} {sure:5.1f} sn  çıkış {sonuc.usage.output_tokens:>4} tok  {durum}")
        except Exception as e:
            print(f"{spec['id']:<28} ✗ {type(e).__name__}: {str(e)[:120]}")


# ─────────────────────────────────────────────────────────────────
#  CLI
# ─────────────────────────────────────────────────────────────────


def _sec(tum: list[dict[str, Any]], secim: str, ad: str) -> list[dict[str, Any]]:
    """'hepsi' · 'A1,B2' · 'A,B' (kategori) · model id listesi."""
    if secim in ("", "hepsi", "all"):
        return tum
    istenen = [x.strip() for x in secim.split(",") if x.strip()]
    secilen = [
        x for x in tum
        if x["id"] in istenen or x.get("kategori") in istenen
    ]
    bilinmeyen = set(istenen) - {x["id"] for x in secilen} - {x.get("kategori") for x in secilen}
    if bilinmeyen:
        raise SystemExit(f"Bilinmeyen {ad}: {', '.join(sorted(bilinmeyen))}")
    return secilen


def main(argv: list[str] | None = None) -> None:
    p = argparse.ArgumentParser(description="Agent'ı altın soru setinde koşturur.")
    p.add_argument("--modeller", default="gpt-5.4-mini",
                   help="modeller.yaml'daki id'ler, virgülle; ya da 'hepsi'")
    p.add_argument("--sorular", default="hepsi",
                   help="soru id'leri veya kategoriler (A,B…), virgülle; ya da 'hepsi'")
    p.add_argument("--tekrar", type=int, default=3,
                   help="her soru kaç kez (tur-arası varyans için ≥3 önerilir)")
    p.add_argument("--paralel", type=int, default=3, help="eşzamanlı session sayısı")
    p.add_argument("--kosu-adi", default=date.today().isoformat(),
                   help="sonuç klasörü: evals/sonuclar/<kosu-adi>/")
    p.add_argument("--zaman-asimi", type=float, default=600.0, help="koşu başına saniye")
    p.add_argument("--sakla", action="store_true", help="session klasörlerini silme")
    p.add_argument("--duman", action="store_true",
                   help="sadece tek tool çağrılı ucuz deneme yap")
    a = p.parse_args(argv)

    modeller = _sec(modelleri_yukle(), a.modeller, "model")

    if a.duman:
        asyncio.run(duman(modeller))
        return

    sorular = _sec(sorulari_yukle(), a.sorular, "soru")
    cikti = SONUC_DIR / a.kosu_adi
    toplam = len(modeller) * len(sorular) * a.tekrar
    print(f"{len(modeller)} model × {len(sorular)} soru × {a.tekrar} tekrar = {toplam} koşu")
    print(f"sandbox: {config.SANDBOX_BACKEND} · çıktı: {cikti.relative_to(KOK)}")

    asyncio.run(toplu_kos(
        modeller, sorular, tekrar=a.tekrar, paralel=a.paralel,
        cikti_dir=cikti, zaman_asimi=a.zaman_asimi, sakla=a.sakla,
    ))
    print(f"\nBitti. Puanlamak için: python -m evals.rapor --kosu-adi {a.kosu_adi}")


if __name__ == "__main__":
    main()
