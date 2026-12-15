"""Faz 3 testi — döngüyü senaryolanmış sahte model ile sürer.

Gerçek model olmadan doğrulananlar: tool dispatch, hata düzeltme,
ardışık hatada kernel restart, artifact tespiti, trace kaydı, SSE akışı.
"""

import asyncio
import json
from pathlib import Path

import pandas as pd

from backend import config
from backend.agent import loop
from backend.agent.llm import LLMError, LLMResult, QuotaError, ToolCall, Usage
from backend.agent.session import AgentSession
from backend.ingest.router import ingest_file

TMP = Path(__file__).parent / "veri"
TMP.mkdir(exist_ok=True)
gecti = basarisiz = 0


def kontrol(baslik, kosul, detay=""):
    global gecti, basarisiz
    if kosul:
        gecti += 1
        print(f"  [OK ] {baslik}")
    else:
        basarisiz += 1
        print(f"  [X  ] {baslik}  {detay}")


class SahteModel:
    """Önceden yazılmış tool çağrılarını sırayla döndürür."""

    def __init__(self, adimlar):
        self.adimlar = list(adimlar)
        self.cagri = 0
        self.gorulen_mesajlar = []

    async def complete(self, messages, tools=None):
        self.cagri += 1
        self.gorulen_mesajlar.append(list(messages))
        if not self.adimlar:
            return LLMResult(text="Bitti.", usage=Usage(10, 5))
        metin, cagrilar = self.adimlar.pop(0)
        tc = [
            ToolCall(id=f"call_{self.cagri}_{i}", name=ad, arguments=arg)
            for i, (ad, arg) in enumerate(cagrilar)
        ]
        return LLMResult(
            text=metin, tool_calls=tc, usage=Usage(100, 40),
            raw_message={"role": "assistant", "content": metin or None,
                         "tool_calls": [
                             {"id": c.id, "type": "function",
                              "function": {"name": c.name,
                                           "arguments": json.dumps(c.arguments)}}
                             for c in tc]},
        )


class KotaBiten:
    async def complete(self, messages, tools=None):
        raise QuotaError("Hesapta kredi kalmadı.")


def veri_hazirla(sid):
    yol = TMP / "satis.csv"
    yol.write_text(
        "bolge;tutar;durum\n"
        "Ege;1.234,56;tamamlandı\nMarmara;12.000,00;tamamlandı\n"
        "Ege;8.750,25;tamamlandı\nMarmara;3.100,00;iptal\n"
        "İç Anadolu;5.400,00;tamamlandı\n",
        encoding="utf-8",
    )
    return ingest_file(sid, yol)


async def senaryo_1():
    print("\n=== SENARYO 1: keşif → hata → düzeltme → grafik → kayıt → bitir ===")
    sid = "agent_s1"
    veri_hazirla(sid)
    oturum = AgentSession(sid)

    model = SahteModel([
        ("Önce şemaya bakayım.", [("get_schema", {"name": "satis"})]),
        ("Bölge kırılımını alayım.",
         [("run_python", {"code": "df = pd.read_parquet(data_path('satis.parquet'))\ndf.groupby('bolgee').tutar.sum()"})]),
        ("Kolon adını yanlış yazmışım, düzeltiyorum.",
         [("run_python", {"code": "ozet = df.groupby('bolge', observed=True).tutar.sum().sort_values(ascending=False)\nozet"})]),
        ("Grafiğe dökeyim.",
         [("run_python", {"code":
            "fig, ax = plt.subplots(figsize=(7,4))\n"
            "ozet.plot.bar(ax=ax, title='Bölgelere Göre Ciro (TL)')\n"
            "ax.set_xlabel('Bölge'); ax.set_ylabel('Ciro (TL)')\n"
            "fig.savefig(artifact_path('bolge_ciro.png'), dpi=110, bbox_inches='tight')\n"
            "plt.close(fig)\n"
            "ozet.reset_index().to_parquet(artifact_path('bolge_ozet.parquet'))"})]),
        ("Özeti kataloğa ekliyorum.",
         [("add_dataset", {"filename": "bolge_ozet.parquet", "name": "bolge_ozet",
                           "note": "bölge bazında toplam ciro"})]),
        ("", [("finish", {
            "summary": "Marmara ve Ege ciroyu domine ediyor.",
            "bulgular": [
                {"metrik": "ciro", "kirilim": {"bolge": "Marmara"}, "deger": 15100.0,
                 "birim": "TL", "kaynak": "a3"},
                {"metrik": "ciro", "kirilim": {"bolge": "Ege"}, "deger": 9984.81,
                 "birim": "TL", "kaynak": "a3"},
            ],
        })]),
    ])

    olaylar = [ev async for ev in loop.run(oturum, "Bölgelere göre ciroyu grafikle", model)]
    tipler = [e.type for e in olaylar]

    kontrol("get_schema sonucu döndü", any(
        e.type == "tool_result" and e.data["name"] == "get_schema" for e in olaylar))
    kontrol("hatalı kolon tool_error üretti", any(
        e.type == "tool_error" and e.data["error_type"] == "KeyError" for e in olaylar),
        f"tipler={tipler}")
    kontrol("hatadan sonra başarılı çalıştırma var", any(
        e.type == "tool_result" and e.data["name"] == "run_python" for e in olaylar))
    grafik = [e for e in olaylar if e.type == "artifact"]
    kontrol("grafik artifact'ı yayınlandı", len(grafik) >= 1, f"{len(grafik)} adet")
    if grafik:
        kontrol("artifact URL'i doğru",
                grafik[0].data["url"] == f"/api/artifacts/{sid}/bolge_ciro.png",
                grafik[0].data["url"])
    kontrol("dataset_ready yayınlandı", "dataset_ready" in tipler)
    kontrol("kataloğa türetilmiş set eklendi",
            AgentSession(sid).catalog.get("bolge_ozet") is not None)
    kontrol("done ile bitti", tipler[-1] == "done")
    kontrol("final özet mesajı geldi", any(
        e.type == "message" and "Marmara" in e.data["text"] for e in olaylar))

    son = olaylar[-1].data
    kontrol("token sayacı işledi", son["usage"]["input"] > 0, str(son["usage"]))

    izler = oturum.read_trace()
    kod_izleri = [i for i in izler if i["type"] == "code"]
    kontrol("trace'e kod yazıldı", len(kod_izleri) == 3, f"{len(kod_izleri)} adet")
    kontrol("trace'te artifact kaydı var", any(i["type"] == "artifact" for i in izler))
    kontrol("trace'te finish var", any(i["type"] == "finish" for i in izler))

    # Yapılandırılmış bulgular (agent/bulgular.py)
    bulgu_ev = [e for e in olaylar if e.type == "findings"]
    kontrol("findings event'i yayınlandı", len(bulgu_ev) == 1, f"{len(bulgu_ev)} adet")
    if bulgu_ev:
        b0 = bulgu_ev[0].data["items"][0]
        kontrol("bulgu kırılımıyla geldi",
                b0["kirilim"] == {"bolge": "Marmara"} and b0["deger"] == 15100.0, str(b0))
    finish_izi = next((i for i in izler if i["type"] == "finish"), {})
    kontrol("trace'e bulgular yazıldı", len(finish_izi.get("bulgular", [])) == 2)
    kontrol("findings, mesajdan ÖNCE geliyor",
            tipler.index("findings") < tipler.index("message"), str(tipler))

    # Kaynak etiketi: model her tool çıktısını [kaynak: aN] ile görüyor.
    son_gorulen = model.gorulen_mesajlar[-1]
    tool_icerikleri = [m["content"] for m in son_gorulen if m.get("role") == "tool"]
    kontrol("tool çıktıları kaynak etiketli",
            tool_icerikleri and tool_icerikleri[0].startswith("[kaynak: a1]")
            and tool_icerikleri[2].startswith("[kaynak: a3]"),
            str([t[:14] for t in tool_icerikleri]))
    kontrol("tool_result event'i kaynak taşıyor", any(
        e.type == "tool_result" and e.data.get("kaynak") == "a3" for e in olaylar))

    # Grafik gerçekten diskte mi?
    png = config.session_dir(sid) / "artifacts" / "bolge_ciro.png"
    kontrol("grafik dosyası diskte", png.exists() and png.stat().st_size > 5000,
            f"{png.stat().st_size if png.exists() else 0} bayt")


async def senaryo_2():
    print("\n=== SENARYO 2: 3 ardışık hata → kernel restart + kurtarma notu ===")
    sid = "agent_s2"
    veri_hazirla(sid)
    oturum = AgentSession(sid)

    bozuk = ("Deniyorum.", [("run_python", {"code": "yok_boyle_degisken + 1"})])
    model = SahteModel([
        ("Değişken tanımlayayım.", [("run_python", {"code": "kalici = 42"})]),
        bozuk, bozuk, bozuk,
        ("Kernel sıfırlandı mı bakayım.", [("run_python", {"code": "kalici"})]),
        ("", [("finish", {"summary": "Test bitti.", "bulgular": []})]),
    ])

    olaylar = [ev async for ev in loop.run(oturum, "hata testi", model)]

    hatalar = [e for e in olaylar if e.type == "tool_error"]
    kontrol("3 hata da yayınlandı", len(hatalar) >= 3, f"{len(hatalar)} adet")
    kontrol("kernel sıfırlama durumu bildirildi", any(
        e.type == "status" and "sıfırlan" in e.data["text"] for e in olaylar))

    # Kurtarma notu modele gerçekten gitti mi?
    son_mesajlar = model.gorulen_mesajlar[-1]
    kontrol("kurtarma notu prompt'a eklendi", any(
        isinstance(m.get("content"), str) and "TÜM DEĞİŞKENLER" in m["content"]
        for m in son_mesajlar))

    # Restart sonrası 'kalici' silinmiş olmalı → NameError
    restart_sonrasi = [e for e in olaylar if e.type in ("tool_error", "tool_result")]
    kontrol("restart sonrası değişken silindi", any(
        e.type == "tool_error" and e.data["error_type"] == "NameError"
        for e in restart_sonrasi[-3:]))


async def senaryo_3():
    print("\n=== SENARYO 3: kredi bitti → net hata, döngü sonlanıyor ===")
    sid = "agent_s3"
    config.session_dir(sid)
    oturum = AgentSession(sid)
    olaylar = [ev async for ev in loop.run(oturum, "merhaba", KotaBiten())]
    kontrol("error event'i geldi", any(e.type == "error" for e in olaylar))
    kontrol("mesaj kredi diyor", any(
        e.type == "error" and "kredi" in e.data["text"].lower() for e in olaylar))
    kontrol("sonsuz döngüye girmedi", len(olaylar) <= 3, f"{len(olaylar)} event")


async def senaryo_4():
    print("\n=== SENARYO 4: SSE ucu gerçek HTTP üzerinden ===")
    from fastapi.testclient import TestClient

    import backend.api.chat as chat_modulu
    from backend.main import app

    sid = "agent_s4"
    veri_hazirla(sid)

    model = SahteModel([
        ("Şemaya bakayım.", [("get_schema", {"name": "satis"})]),
        ("", [("finish", {"summary": "Toplam ciro 30.484,81 TL.", "bulgular": [
            {"metrik": "ciro", "kirilim": {}, "deger": 30484.81, "birim": "TL"}]})]),
    ])
    chat_modulu.build_backend = lambda: model  # gerçek modeli devre dışı bırak

    with TestClient(app) as c:
        r = c.post("/api/chat", json={"session_id": sid, "message": "özet ver"})
        kontrol("HTTP 200", r.status_code == 200, str(r.status_code))
        kontrol("content-type event-stream",
                "text/event-stream" in r.headers.get("content-type", ""),
                r.headers.get("content-type", ""))

        olaylar = [json.loads(s[6:]) for s in r.text.splitlines() if s.startswith("data: ")]
        tipler = [o["type"] for o in olaylar]
        kontrol("SSE event'leri ayrıştırılabildi", len(olaylar) >= 4, str(tipler))
        kontrol("tool_call akışta var", "tool_call" in tipler, str(tipler))
        kontrol("done ile kapandı", tipler[-1] == "done", str(tipler))
        kontrol("Türkçe karakter bozulmadı", any(
            "ciro" in o.get("text", "") for o in olaylar if o["type"] == "message"))

        # Grafik servisi (senaryo 1'in ürettiği dosya)
        r2 = c.get("/api/artifacts/agent_s1/bolge_ciro.png")
        kontrol("artifact servisi çalışıyor", r2.status_code == 200, str(r2.status_code))
        kontrol("artifact image/png", r2.headers.get("content-type") == "image/png")
        r3 = c.get("/api/artifacts/agent_s1/../../../config.py")
        kontrol("yol geçişi engellendi", r3.status_code in (404, 415), str(r3.status_code))

        r4 = c.get(f"/api/sessions/{sid}/trace")
        kontrol("trace ucu çalışıyor", r4.status_code == 200 and r4.json()["steps"])


async def senaryo_5():
    """Büyük çıktı boru hattını çökertmemeli.

    GERÇEK HATA (#28): kernel bir çalıştırmanın çıktısını 200.000 karakterde
    kırpıyor ama backend satırı asyncio'nun varsayılan 64 KB tamponuyla
    okuyordu. Türkçe metinde UTF-8 + JSON escape ile satır 400 KB'a çıkıyor
    → `ValueError: Separator is found, but chunk is longer than limit` →
    run_python sessizce ölüyor ve modele anlamsız bir mesaj gidiyordu.
    """
    print("\n=== SENARYO 5: büyük çıktı (boru hattı tamponu) ===")
    from backend.sandbox.manager import manager

    sid = "agent_s5"
    config.session_dir(sid)
    kernel = await manager.get(sid)

    r = await kernel.execute("print('x' * 300_000)")
    kontrol("300k karakter çökertmiyor", r.ok, f"{r.error_type}: {r.stdout[:120]}")
    kontrol("çıktı geldi", len(r.stdout) > 100_000, f"{len(r.stdout)} karakter")

    # Türkçe: UTF-8'de çok baytlı, JSON escape ile satır iki katına çıkıyor.
    r2 = await kernel.execute("print('şğüöçİ' * 42_000)")
    kontrol("Türkçe büyük çıktı çökertmiyor", r2.ok, str(r2.error_type))

    # En kritik kontrol: kernel hâlâ konuşabiliyor mu?
    r3 = await kernel.execute("print(6 * 7)")
    kontrol("kernel büyük çıktıdan sonra ayakta", r3.ok and "42" in r3.stdout,
            f"ok={r3.ok} stdout={r3.stdout[:80]!r}")


async def senaryo_6():
    """Boşta kalan kernel'ın container'ı bırakılmalı.

    GERÇEK HATA: container'ı kapatan tek yol `DELETE /sessions/{id}` idi,
    frontend onu hiç çağırmıyordu ve sunucuda hiçbir güvenlik ağı yoktu.
    Ölçüldü: her sayfa yenilemesi 2 container açıyordu (React StrictMode
    effect'i bilerek iki kez çalıştırıyor) ve hiçbiri kapanmıyordu —
    yarım saatte Docker'da onlarca ölü container, her biri 2 GB / 2 CPU.

    Ayrıca: zaman damgası önce SADECE get()'in başında işaretleniyordu;
    start() saniyeler sürebildiği için kernel daha doğarken bayat
    sayılabiliyordu. Bu test onu da kilitliyor ("TAZE toplanmıyor").
    """
    print("\n=== SENARYO 6: boşta kalan kernel toplanıyor ===")
    from backend.sandbox.manager import manager

    sid = "agent_s6"
    config.session_dir(sid)
    kernel = await manager.get(sid)
    kontrol("kernel açıldı", kernel.alive)

    n = await manager._bir_tur_topla()
    kontrol("TAZE kernel toplanmıyor", n == 0 and sid in manager._kernels, f"n={n}")

    # Bayatlat: son kullanımı zaman aşımının ötesine it.
    manager._son_kullanim[sid] -= config.SANDBOX_IDLE_TIMEOUT_SEC + 5
    n = await manager._bir_tur_topla()
    kontrol("BAYAT kernel toplanıyor", n == 1, f"n={n}")
    kontrol("havuzdan düştü", sid not in manager._kernels)
    kontrol("zaman damgası da silindi", sid not in manager._son_kullanim)

    # Toplanmak veri kaybı DEĞİL: sonraki istek kernel'ı yeniden açar.
    k2 = await manager.get(sid)
    r = await k2.execute("print(6 * 7)")
    kontrol("toplandıktan sonra yeniden açılıyor", k2.alive and "42" in r.stdout,
            f"ok={r.ok} stdout={r.stdout[:60]!r}")

    manager.toplayiciyi_baslat()
    gorev = manager._toplayici
    manager.toplayiciyi_baslat()
    kontrol("toplayıcı görevi çalışıyor", gorev is not None and not gorev.done())
    kontrol("ikinci başlatma yeni görev açmıyor", manager._toplayici is gorev)


async def senaryo_7():
    """Yapılandırılmış bulgular: hatalı bulgu reddedilir, model düzeltir.

    NEDEN: eval sayısal doğruluğu (kırılım, değer) çifti üstünden ölçüyor.
    Düzyazıdan sayı toplamak yer değiştirmiş cevabı doğru sayardı (hata #25).
    Doğrulama handler'da: tüm sağlayıcılara aynı kural (strict JSON şeması
    OpenRouter'da yok — açsaydık şema uyumu metriği OpenAI lehine kayardı).
    """
    print("\n=== SENARYO 7: bulgular doğrulanıyor, hatalı olan reddediliyor ===")
    from backend.agent.bulgular import MAX_RED, dogrula

    # ── doğrulayıcının kendisi ────────────────────────────────
    _, h = dogrula(None)
    kontrol("bulgular eksik → hata", h is not None and "eksik" in h)
    _, h = dogrula([{"metrik": "ciro", "deger": "4,2 mn", "kirilim": {}}])
    kontrol("metin değer → hata", h is not None and "deger" in h, str(h)[:80])
    _, h = dogrula([{"metrik": "ciro", "deger": True, "kirilim": {}}])
    kontrol("bool değer → hata (StrictInt)", h is not None)
    _, h = dogrula([{"metrik": "ciro", "deger": float("nan"), "kirilim": {}}])
    kontrol("NaN → hata", h is not None)
    temiz, h = dogrula([{"metrik": "pay", "deger": 42, "kirilim": {"yas": 27}}])
    kontrol("int değer + sayısal kırılım kabul, kırılım metne çevrildi",
            h is None and temiz[0]["kirilim"] == {"yas": "27"}, str(temiz))
    temiz, h = dogrula([])
    kontrol("boş liste geçerli (sayısal bulgu yok)", h is None and temiz == [])

    # ── döngüde: önce hatalı, sonra düzeltilmiş finish ─────────
    sid = "agent_s7"
    veri_hazirla(sid)
    oturum = AgentSession(sid)
    model = SahteModel([
        ("", [("get_schema", {"name": "satis"})]),
        ("", [("finish", {"summary": "Toplam 30.484,81 TL.",
                          "bulgular": [{"metrik": "ciro", "deger": "30.484,81",
                                        "kirilim": {}}]})]),
        ("", [("finish", {"summary": "Toplam 30.484,81 TL.",
                          "bulgular": [{"metrik": "ciro", "deger": 30484.81,
                                        "kirilim": {}, "kaynak": "a1"}]})]),
    ])
    olaylar = [ev async for ev in loop.run(oturum, "toplam ciro?", model)]
    hatalar = [e for e in olaylar if e.type == "tool_error"]
    kontrol("hatalı bulgu BulguSemasi hatası üretti",
            any(e.data["error_type"] == "BulguSemasi" for e in hatalar))
    kontrol("model düzeltti, finish kabul edildi",
            oturum.finished and oturum.final_bulgular
            and oturum.final_bulgular[0]["deger"] == 30484.81)
    izler = oturum.read_trace()
    kontrol("red trace'e yazıldı (eval şema ihlalini sayabilsin)",
            sum(1 for i in izler if i["type"] == "finish_reddedildi") == 1)

    # ── tavan: hep hatalı → bulgusuz kabul, takılmıyor ─────────
    sid = "agent_s7b"
    veri_hazirla(sid)
    oturum = AgentSession(sid)
    kotu = ("", [("finish", {"summary": "Rapor.", "bulgular": "yok"})])
    model = SahteModel([kotu] * (MAX_RED + 1))
    olaylar = [ev async for ev in loop.run(oturum, "özet", model)]
    tipler = [e.type for e in olaylar]
    kontrol(f"{MAX_RED} redden sonra bulgusuz kabul edildi",
            oturum.finished and oturum.bulgular_gecersiz and oturum.final_bulgular == [])
    bulgu_ev = [e for e in olaylar if e.type == "findings"]
    kontrol("arayüze 'geçersiz' işaretiyle gitti",
            bulgu_ev and bulgu_ev[0].data["invalid"] is True, str(tipler))
    kontrol("rapor yine de gösterildi",
            any(e.type == "message" and e.data["text"] == "Rapor." for e in olaylar))

    # ── finish'siz bitiş: bir kez hatırlatılıyor ───────────────
    # ÖLÇÜLDÜ: gpt-5.4-mini ilk eval koşusunda 23 sorunun 15'inde doğru cevabı
    # düz metinle verip finish'i atladı → bulgu tablosu ve ölçüm kayboluyordu.
    sid = "agent_s7c"
    veri_hazirla(sid)
    oturum = AgentSession(sid)
    model = SahteModel([
        ("", [("get_schema", {"name": "satis"})]),
        ("Toplam ciro 30.484,81 TL. [kaynak: a1]", []),          # düz metin, finish yok
        ("", [("finish", {"summary": "Toplam ciro 30.484,81 TL. [kaynak: a1]",
                          "bulgular": [{"metrik": "ciro", "kirilim": {}, "deger": 30484.81,
                                        "kaynak": "a1"}]})]),
    ])
    olaylar = [ev async for ev in loop.run(oturum, "toplam ciro?", model)]
    kontrol("düz metin cevaptan sonra hatırlatıldı ve finish geldi",
            oturum.finished and oturum.final_bulgular, str([e.type for e in olaylar]))
    hatirlatma = [m for m in model.gorulen_mesajlar[-1]
                  if m.get("role") == "user" and "finish" in str(m.get("content"))]
    kontrol("modele hatırlatma mesajı gitti", len(hatirlatma) == 1)
    kontrol("trace'e finish_hatirlatildi yazıldı",
            any(i["type"] == "finish_hatirlatildi" for i in oturum.read_trace()))
    mesajlar = [e.data["text"] for e in olaylar if e.type in ("message", "thinking")]
    kontrol("[kaynak: aN] etiketi kullanıcıya gitmiyor",
            mesajlar and not any("[kaynak" in m for m in mesajlar), str(mesajlar))

    # İkinci kez düz metin → kabul (sonsuz hatırlatma yok)
    model = SahteModel([("Cevap bu.", []), ("Yine cevap bu.", [])])
    olaylar = [ev async for ev in loop.run(oturum, "başka?", model)]
    kontrol("ikinci düz metin kabul edildi, tur bitti",
            olaylar[-1].type == "done" and model.cagri == 2
            and any(e.type == "message" and e.data["text"] == "Yine cevap bu." for e in olaylar))

    # ── finish METİN olarak yazıldı → ayrıştırılıp kabul ────────
    # ÖLÇÜLDÜ (eval 2026-12-09): gpt-oss-120b 69 koşunun 11'inde finish
    # JSON'unu araç yerine metin olarak yazdı; kullanıcı ham JSON gördü.
    bulgu_json = ('{"summary": "Toplam ciro 30.484,81 TL.", "bulgular": '
                  '[{"metrik": "ciro", "kirilim": {}, "deger": 30484.81, "kaynak": "a1"}]}')
    for etiket, metin in [
        ("düz JSON", bulgu_json),
        ("```json çitli", f"```json\n{bulgu_json}\n```"),
        ('{"name":"finish","arguments":…} sarmalı',
         f'{{"name": "finish", "arguments": {bulgu_json}}}'),
    ]:
        sid = "agent_s7d"
        veri_hazirla(sid)
        oturum = AgentSession(sid)
        model = SahteModel([("", [("get_schema", {"name": "satis"})]), (metin, [])])
        olaylar = [ev async for ev in loop.run(oturum, "toplam ciro?", model)]
        mesajlar = [e.data["text"] for e in olaylar if e.type == "message"]
        kontrol(f"metin finish ({etiket}) kabul edildi, hatırlatmaya gerek kalmadı",
                oturum.finished and oturum.final_bulgular and model.cagri == 2,
                str([e.type for e in olaylar]))
        kontrol(f"metin finish ({etiket}): kullanıcı ham JSON değil raporu görüyor",
                mesajlar == ["Toplam ciro 30.484,81 TL."], str(mesajlar))
    kontrol("trace'e finish_metinden yazıldı (eval ayrı sayabilsin)",
            any(i["type"] == "finish_metinden" for i in oturum.read_trace()))

    # Metin finish ama bulgular hatalı → AYNI doğrulama, hata geri gider
    sid = "agent_s7e"
    veri_hazirla(sid)
    oturum = AgentSession(sid)
    model = SahteModel([
        ('{"summary": "Toplam 30 bin.", "bulgular": [{"metrik": "ciro", "deger": "30 bin", '
         '"kirilim": {}}]}', []),
        ("", [("finish", {"summary": "Toplam 30.484,81 TL.",
                          "bulgular": [{"metrik": "ciro", "kirilim": {}, "deger": 30484.81}]})]),
    ])
    olaylar = [ev async for ev in loop.run(oturum, "toplam ciro?", model)]
    geri = [m for m in model.gorulen_mesajlar[-1] if m.get("role") == "user"]
    kontrol("metin finish'teki hatalı bulgu reddedildi, model düzeltti",
            oturum.finished and oturum.final_bulgular[0]["deger"] == 30484.81
            and "ARAÇ olarak" in str(geri[-1].get("content")), str(geri[-1])[:120])

    # summary'si olmayan JSON finish sayılmaz → normal hatırlatma yolu
    model = SahteModel([('{"toplam": 30484.81}', []), ("Toplam 30.484,81 TL.", [])])
    oturum = AgentSession("agent_s7e")
    _ = [ev async for ev in loop.run(oturum, "toplam?", model)]
    kontrol("summary'siz JSON finish sayılmadı (hatırlatıldı)",
            not oturum.finished and any(i["type"] == "finish_hatirlatildi"
                                        for i in oturum.read_trace()))

    # ── BOŞ cevap → hatırlatılıyor ─────────────────────────────
    # ÖLÇÜLDÜ (eval 2026-12-09): gpt-5.4-mini A3/C2'de doğru SQL sonucunu alıp
    # boş cevapla bitirdi; eski koşul `metin.strip()` hatırlatmayı atlıyordu.
    sid = "agent_s7f"
    veri_hazirla(sid)
    oturum = AgentSession(sid)
    model = SahteModel([
        ("", [("get_schema", {"name": "satis"})]),
        ("", []),                                                   # boş cevap
        ("", [("finish", {"summary": "Toplam 30.484,81 TL.", "bulgular": []})]),
    ])
    olaylar = [ev async for ev in loop.run(oturum, "toplam ciro?", model)]
    kontrol("boş cevaptan sonra hatırlatıldı ve finish geldi",
            oturum.finished and model.cagri == 3, str([e.type for e in olaylar]))
    kontrol("boş cevap için ayrı hatırlatma metni gitti",
            any("Boş bir cevap" in str(m.get("content")) for m in model.gorulen_mesajlar[-1]))

    # Hatırlatmaya rağmen yine boş → kullanıcı sessiz kalmıyor
    model = SahteModel([("", []), ("", [])])
    olaylar = [ev async for ev in loop.run(oturum, "başka?", model)]
    kontrol("iki kez boş cevap: kullanıcıya durum mesajı gitti, tur bitti",
            olaylar[-1].type == "done" and model.cagri == 2
            and any(e.type == "status" and "cevap üretmeden" in e.data["text"] for e in olaylar),
            str([e.type for e in olaylar]))

    # ── yeni tur durumu sıfırlıyor ─────────────────────────────
    model = SahteModel([("", [("finish", {"summary": "İkinci.", "bulgular": []})])])
    _ = [ev async for ev in loop.run(oturum, "tekrar", model)]
    kontrol("yeni turda red sayacı ve geçersiz bayrağı sıfırlandı",
            oturum.bulgu_red_sayisi == 0 and not oturum.bulgular_gecersiz)


async def main():
    await senaryo_1()
    await senaryo_2()
    await senaryo_3()
    await senaryo_4()
    await senaryo_5()
    await senaryo_6()
    await senaryo_7()
    from backend.sandbox.manager import manager
    await manager.shutdown()
    print(f"\n{'=' * 62}\nGECTI: {gecti}   BASARISIZ: {basarisiz}")


asyncio.run(main())
