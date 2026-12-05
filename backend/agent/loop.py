"""ReAct döngüsü — projenin kalbi.

    düşün → bir tool çağır → sonucu gör → tekrar düşün

Baştan tam plan yapmak yerine adım adım ilerlenir; veri analizinde doğru
desen budur, çünkü bir sonraki adım önceki adımın çıktısına bağlıdır.

Döngü event üretir, HTTP bilmez. api/chat.py bu event'leri SSE'ye çevirir.
"""

from __future__ import annotations

import logging
from collections.abc import AsyncIterator

from backend import config
from backend.agent import prompts, tools
from backend.agent.events import Event
from backend.agent.llm import LLMBackend, LLMError, QuotaError, ToolCall
from backend.agent.session import AgentSession, etiketleri_temizle
from backend.sandbox.manager import SandboxUnavailable

log = logging.getLogger(__name__)


async def run(
    session: AgentSession, user_message: str, backend: LLMBackend
) -> AsyncIterator[Event]:
    """Bir kullanıcı mesajını uçtan uca işler ve akış üretir."""
    session.yeni_tur()
    session.trace("user", text=user_message)

    mesajlar: list[dict] = [
        {"role": "system", "content": prompts.build_system_prompt(
            session.catalog.as_prompt_block()
        )},
        *session.history,
        {"role": "user", "content": user_message},
    ]

    ardisik_hata = 0
    adim = 0
    giris_token = cikis_token = 0
    finish_hatirlatildi = False

    log.info("[%s] TUR BAŞLADI · model=%s · soru=%r",
             session.id, getattr(backend, "model", config.MODEL), user_message[:120])
    yield Event.status("Analiz başlıyor…")

    for adim in range(1, config.MAX_ITERATIONS + 1):
        try:
            sonuc = await backend.complete(mesajlar, tools=tools.TOOLS)
        except QuotaError as e:
            # Beklemek çözmez — kullanıcıyı doğru yere yönlendir.
            yield Event.error(str(e))
            return
        except LLMError as e:
            yield Event.error(str(e))
            return

        giris_token += sonuc.usage.input_tokens
        cikis_token += sonuc.usage.output_tokens
        log.info(
            "[%s] adım %d/%d · token %d giriş / %d çıkış (toplam %d/%d) · "
            "istenen tool: %s",
            session.id, adim, config.MAX_ITERATIONS,
            sonuc.usage.input_tokens, sonuc.usage.output_tokens,
            giris_token, cikis_token,
            ", ".join(c.name for c in sonuc.tool_calls) or "(yok — cevap veriyor)",
        )

        metin = etiketleri_temizle(sonuc.text)

        # finish'siz bitiş: model cevabı düz metinle verip duruyor. Bulgu
        # tablosu ve eval'in yapılandırılmış ölçümü finish'e bağlı, o yüzden
        # BİR KEZ hatırlat. ÖLÇÜLDÜ: gpt-5.4-mini ilk eval koşusunda 23
        # sorunun 15'inde doğru cevabı bulup finish'i atladı; eski uygulama
        # loglarında da 5 oturumun 3'ünde aynı davranış var — bulgular
        # alanından önce de böyleydi. İkinci kez düz metin gelirse kabul.
        if not sonuc.wants_tools and metin.strip() and not finish_hatirlatildi:
            finish_hatirlatildi = True
            log.info("[%s] adım %d · finish çağrılmadı — bir kez hatırlatılıyor",
                     session.id, adim)
            session.trace("finish_hatirlatildi", text=metin)
            yield Event.thinking(metin)  # taslak cevap görünür kalsın (şeffaflık)
            mesajlar.append({"role": "assistant", "content": sonuc.text})
            mesajlar.append({"role": "user", "content": prompts.FINISH_HATIRLATMA})
            continue

        # Modelin düz metni: tool çağırıyorsa ara düşünce, çağırmıyorsa cevap.
        if metin.strip():
            yield (
                Event.thinking(metin)
                if sonuc.wants_tools
                else Event.message(metin)
            )

        if not sonuc.wants_tools:
            session.history += [
                {"role": "user", "content": user_message},
                {"role": "assistant", "content": sonuc.text},
            ]
            session.trace("assistant", text=sonuc.text)
            log.info("[%s] TUR BİTTİ · %d adım · %d giriş / %d çıkış token",
                     session.id, adim, giris_token, cikis_token)
            yield Event.done(
                steps=adim, input_tokens=giris_token, output_tokens=cikis_token
            )
            return

        mesajlar.append(sonuc.raw_message or {
            "role": "assistant",
            "content": sonuc.text or None,
            "tool_calls": [
                {"id": c.id, "type": "function",
                 "function": {"name": c.name, "arguments": "{}"}}
                for c in sonuc.tool_calls
            ],
        })

        for cagri in sonuc.tool_calls:
            # Kodu ANINDA göster — kullanıcı beklerken ne yapıldığını görsün.
            yield Event.tool_call(cagri.id, cagri.name, cagri.arguments)

            # Argümanları TAM logla: SQL ekranda gizli olsa bile burada durur.
            log.debug("[%s] adım %d · %s çağrılıyor · args=%r",
                      session.id, adim, cagri.name, cagri.arguments)
            try:
                tool_sonuc = await tools.dispatch(session, cagri.name, cagri.arguments)
            except SandboxUnavailable as e:
                log.error("[%s] adım %d · SANDBOX ÖLÜ · %s", session.id, adim, e)
                # Altyapı sorunu — model bunu kod yazarak çözemez, durdur.
                yield Event.error(str(e))
                return

            if tool_sonuc.ok:
                log.info("[%s] adım %d · %s OK · %d ms · çıktı %d karakter%s",
                         session.id, adim, cagri.name, tool_sonuc.duration_ms,
                         len(tool_sonuc.text or ""),
                         f" · artifact: {tool_sonuc.artifacts}" if tool_sonuc.artifacts else "")
            else:
                # Hata mesajının TAMAMI dosyaya gitsin — kırpılmış traceback
                # ile hata aramak zaman kaybı.
                log.warning("[%s] adım %d · %s HATA (%s)\n%s",
                            session.id, adim, cagri.name,
                            tool_sonuc.error_type, tool_sonuc.text)

            # Her çıktıya kısa bir etiket: model finish'teki bulgunun hangi
            # çıktıdan geldiğini `kaynak: "a3"` diye belirtebilsin. Eval bunu
            # kaynağa bağlılık kontrolünde kullanıyor (bkz. agent/bulgular.py).
            kaynak = session.yeni_kaynak()

            for ev in _sonuc_eventleri(session, cagri, tool_sonuc, kaynak):
                yield ev

            mesajlar.append({
                "role": "tool",
                "tool_call_id": cagri.id,
                "content": f"[kaynak: {kaynak}]\n{tool_sonuc.text or '(çıktı yok)'}",
            })

            if not tool_sonuc.ok:
                ardisik_hata += 1
                if ardisik_hata >= config.MAX_CONSECUTIVE_ERRORS:
                    # Aynı duvara toslamayı sürdürmesin: kernel'ı sıfırla,
                    # yaklaşımını değiştirmesi için açık talimat ver.
                    log.warning(
                        "[%s] adım %d · %d ardışık hata → KERNEL SIFIRLANIYOR",
                        session.id, adim, config.MAX_CONSECUTIVE_ERRORS,
                    )
                    yield Event.status(
                        "Aynı hata tekrarlıyor — kernel sıfırlanıyor, "
                        "yaklaşım değiştiriliyor…"
                    )
                    kernel = await session.kernel()
                    await kernel.restart()
                    mesajlar.append(
                        {"role": "user", "content": prompts.KURTARMA_NOTU}
                    )
                    ardisik_hata = 0
            else:
                ardisik_hata = 0

        if session.finished:
            ozet = session.final_summary
            if session.final_bulgular or session.bulgular_gecersiz:
                yield Event.findings(session.final_bulgular, session.bulgular_gecersiz)
            if ozet.strip():
                yield Event.message(ozet)
            session.history += [
                {"role": "user", "content": user_message},
                {"role": "assistant", "content": ozet},
            ]
            yield Event.done(
                steps=adim, input_tokens=giris_token, output_tokens=cikis_token
            )
            return

    # Bütçe bitti — yarım kalmış olabilir, kullanıcıya açıkça söyle.
    log.warning("[%s] BÜTÇE BİTTİ · %d adım sınırına ulaşıldı · %d/%d token",
                session.id, config.MAX_ITERATIONS, giris_token, cikis_token)
    yield Event.status(
        f"{config.MAX_ITERATIONS} adım sınırına ulaşıldı. "
        "Soruyu daraltarak tekrar sorabilirsin."
    )
    yield Event.done(
        steps=adim,
        input_tokens=giris_token,
        output_tokens=cikis_token,
        reason="iteration_budget_exhausted",
    )


def _sonuc_eventleri(
    session: AgentSession, cagri: ToolCall, sonuc: tools.ToolResult, kaynak: str = ""
):
    """Bir tool sonucundan çıkan event'ler."""
    if sonuc.ok:
        yield Event.tool_result(
            cagri.id, cagri.name, sonuc.text, sonuc.duration_ms, kaynak=kaynak
        )
    else:
        # Hatayı GİZLEME. Agent'ın toparlandığını görmek güven artırır.
        yield Event.tool_error(
            cagri.id, cagri.name, sonuc.error_type or "Error", sonuc.text, kaynak=kaynak
        )

    for dosya in sonuc.artifacts:
        yield Event.artifact(session.id, dosya)

    if cagri.name == "add_dataset" and sonuc.ok and session.catalog.all():
        ds = session.catalog.all()[-1]
        yield Event.dataset_ready(ds.name, ds.row_count, ds.col_count)
