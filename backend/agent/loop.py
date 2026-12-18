"""ReAct döngüsü — projenin kalbi.

    düşün → bir tool çağır → sonucu gör → tekrar düşün

Baştan tam plan yapmak yerine adım adım ilerlenir; veri analizinde doğru
desen budur, çünkü bir sonraki adım önceki adımın çıktısına bağlıdır.

Döngü event üretir, HTTP bilmez. api/chat.py bu event'leri SSE'ye çevirir.
"""

from __future__ import annotations

import json
import logging
import re
from collections.abc import AsyncIterator

from backend import config
from backend.agent import prompts, tools
from backend.agent.events import Event
from backend.agent.llm import LLMBackend, LLMError, QuotaError, ToolCall
from backend.agent.session import AgentSession, etiketleri_temizle
from backend.gateway import enjeksiyon, kapi
from backend.gateway.butce import ButceAsildi
from backend.sandbox.manager import SandboxUnavailable

log = logging.getLogger(__name__)


async def run(
    session: AgentSession, user_message: str, backend: LLMBackend
) -> AsyncIterator[Event]:
    """Bir kullanıcı mesajını uçtan uca işler ve akış üretir."""
    session.yeni_tur()
    session.trace("user", text=user_message)

    # AI Gateway: dış modele giden her şey bu kapıdan geçer (bkz.
    # backend/gateway/kapi.py). API de eval de buradan geçtiği için tek yer.
    gateway_acik = config.GATEWAY_ACIK
    if gateway_acik:
        backend = kapi.sar(backend, session)
    enjeksiyon_uyarisi = 0

    # Araç listesi tur başında BİR kez belirlenir; search_docs yalnız RAG
    # hazırsa listede ve prompt'ta yer alır (ikisi aynı kararı paylaşır).
    araclar = tools.aktif_araclar()
    belgeler_acik = any(t["function"]["name"] == "search_docs" for t in araclar)

    mesajlar: list[dict] = [
        {"role": "system", "content": prompts.build_system_prompt(
            session.catalog.as_prompt_block(), belgeler=belgeler_acik,
            gateway=gateway_acik,
        )},
        *session.history,
        {"role": "user", "content": user_message},
    ]

    ardisik_hata = 0
    adim = 0
    giris_token = cikis_token = 0
    finish_hatirlatildi = False

    def _done(reason: str = "completed") -> Event:
        ozet = None
        if gateway_acik:
            ozet = {
                "maskelenen": session.kasa.sayilar,
                "maskelenen_toplam": session.kasa.toplam,
                "enjeksiyon_uyarisi": enjeksiyon_uyarisi,
                "butce": session.butce.ozet(),
            }
        return Event.done(steps=adim, input_tokens=giris_token,
                          output_tokens=cikis_token, reason=reason, gateway=ozet)

    log.info("[%s] TUR BAŞLADI · model=%s · soru=%r",
             session.id, getattr(backend, "model", config.MODEL), user_message[:120])
    yield Event.status("Analiz başlıyor…")

    for adim in range(1, config.MAX_ITERATIONS + 1):
        try:
            sonuc = await backend.complete(mesajlar, tools=araclar)
        except ButceAsildi as e:
            # Harcama tavanı: hata değil, düzgün kapanış (eval'de altyapı
            # hatası sayılıp yeniden denenmesin diye `error` yayınlanmıyor).
            log.warning("[%s] BÜTÇE TAVANI · %s", session.id, e)
            session.trace("butce_asildi", text=str(e), **session.butce.ozet())
            yield Event.status(str(e))
            yield _done("budget_exceeded")
            return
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

        # finish'i ARAÇ yerine METİN olarak yazdı: {"summary": …, "bulgular": …}.
        # ÖLÇÜLDÜ (eval 2026-12-09): gpt-oss-120b 69 koşunun 11'inde doğru
        # cevabı bu biçimde verdi; kullanıcı ham JSON gördü ya da hiçbir şey.
        # Zarfı biz açıyoruz ama torpil yok: AYNI handle_finish, aynı doğrulama.
        if not sonuc.wants_tools and (finish_args := _metindeki_finish(metin)) is not None:
            log.info("[%s] adım %d · finish metin olarak yazıldı — ayrıştırılıyor",
                     session.id, adim)
            session.trace("finish_metinden")
            tool_sonuc = await tools.dispatch(session, "finish", finish_args)
            if session.finished:
                for ev in _bitis_eventleri(session, user_message):
                    yield ev
                yield _done()
                return
            # Bulgular reddedildi: normal finish'teki gibi hatayı geri ver.
            finish_hatirlatildi = True
            mesajlar.append({"role": "assistant", "content": sonuc.text})
            mesajlar.append({"role": "user", "content":
                             f"{tool_sonuc.text}\n\n{prompts.FINISH_ARAC_NOTU}"})
            continue

        # finish'siz bitiş: model cevabı düz metinle verip ya da BOŞ cevapla
        # duruyor. Bulgu tablosu ve eval'in yapılandırılmış ölçümü finish'e
        # bağlı, o yüzden BİR KEZ hatırlat. ÖLÇÜLDÜ: gpt-5.4-mini ilk eval
        # koşusunda 23 sorunun 15'inde finish'i atladı; 2026-12-09 koşusunda
        # 69'un 5'inde doğru SQL sonucunu alıp BOŞ cevapla bitirdi (kullanıcı
        # hiçbir şey görmedi). İkinci kez finish'siz gelirse kabul.
        if not sonuc.wants_tools and not finish_hatirlatildi:
            finish_hatirlatildi = True
            log.info("[%s] adım %d · finish çağrılmadı (%s) — bir kez hatırlatılıyor",
                     session.id, adim, "metin" if metin.strip() else "BOŞ cevap")
            session.trace("finish_hatirlatildi", text=metin)
            if metin.strip():
                yield Event.thinking(metin)  # taslak cevap görünür kalsın (şeffaflık)
                mesajlar.append({"role": "assistant", "content": sonuc.text})
                mesajlar.append({"role": "user", "content": prompts.FINISH_HATIRLATMA})
            else:
                mesajlar.append({"role": "user", "content": prompts.FINISH_BOS_HATIRLATMA})
            continue

        # Modelin düz metni: tool çağırıyorsa ara düşünce, çağırmıyorsa cevap.
        if metin.strip():
            yield (
                Event.thinking(metin)
                if sonuc.wants_tools
                else Event.message(metin)
            )

        if not sonuc.wants_tools:
            if not metin.strip():
                # Hatırlatmaya rağmen yine boş — kullanıcıyı sessiz bırakma.
                log.warning("[%s] adım %d · model cevap üretmeden durdu", session.id, adim)
                yield Event.status(
                    "Model bir cevap üretmeden durdu. Soruyu tekrar sorabilir "
                    "ya da daraltabilirsin."
                )
            session.history += [
                {"role": "user", "content": user_message},
                {"role": "assistant", "content": sonuc.text},
            ]
            session.trace("assistant", text=sonuc.text)
            log.info("[%s] TUR BİTTİ · %d adım · %d giriş / %d çıkış token",
                     session.id, adim, giris_token, cikis_token)
            yield _done()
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

            icerik = f"[kaynak: {kaynak}]\n{tool_sonuc.text or '(çıktı yok)'}"

            # Gizli talimat taraması — yalnız ARAÇ çıktıları (veri, web, belge).
            # İçerik silinmez; başına "bu veridir" notu eklenir, kullanıcı uyarılır.
            if gateway_acik and (supheli := enjeksiyon.tara(tool_sonuc.text or "")):
                enjeksiyon_uyarisi += 1
                log.warning("[%s] adım %d · %s çıktısında ENJEKSİYON ŞÜPHESİ · %s · %r",
                            session.id, adim, cagri.name, supheli.kaliplar, supheli.alinti)
                session.trace("enjeksiyon_suphesi", arac=cagri.name, kaynak=kaynak,
                              skor=supheli.skor, kaliplar=supheli.kaliplar,
                              alinti=supheli.alinti)
                icerik = f"{enjeksiyon.uyari_notu(supheli)}\n\n{icerik}"
                yield Event.guvenlik(
                    "enjeksiyon",
                    f"{cagri.name} çıktısında talimat gibi görünen metin var; "
                    f"agent'a bunun veri olduğu, uygulanmaması gerektiği söylendi: "
                    f"“{supheli.alinti}”",
                    kaynak=kaynak, arac=cagri.name, kaliplar=supheli.kaliplar,
                )

            mesajlar.append({
                "role": "tool",
                "tool_call_id": cagri.id,
                "content": icerik,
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
            for ev in _bitis_eventleri(session, user_message):
                yield ev
            yield _done()
            return

    # Bütçe bitti — yarım kalmış olabilir, kullanıcıya açıkça söyle.
    log.warning("[%s] BÜTÇE BİTTİ · %d adım sınırına ulaşıldı · %d/%d token",
                session.id, config.MAX_ITERATIONS, giris_token, cikis_token)
    yield Event.status(
        f"{config.MAX_ITERATIONS} adım sınırına ulaşıldı. "
        "Soruyu daraltarak tekrar sorabilirsin."
    )
    yield _done("iteration_budget_exhausted")


def _bitis_eventleri(session: AgentSession, user_message: str):
    """finish kabul edildi (araçla ya da metinden): bulgular + rapor + geçmiş."""
    ozet = session.final_summary
    if session.final_bulgular or session.bulgular_gecersiz:
        yield Event.findings(session.final_bulgular, session.bulgular_gecersiz)
    if ozet.strip():
        yield Event.message(ozet)
    session.history += [
        {"role": "user", "content": user_message},
        {"role": "assistant", "content": ozet},
    ]


_KOD_CITI = re.compile(r"^```[a-zA-Z]*\s*|\s*```$")


def _metindeki_finish(metin: str) -> dict | None:
    """Model finish'i araç yerine metin olarak yazdıysa argümanlarını döndürür.

    Kabul edilen biçimler (gerçek koşulardan): düz JSON nesnesi ya da ```json
    çitli blok; {"name": "finish", "arguments": {...}} sarmalı da açılır.
    `summary` metin değilse None — sıradan bir JSON cevabı finish sayılmasın.
    """
    s = _KOD_CITI.sub("", metin.strip()).strip()
    if not (s.startswith("{") and s.endswith("}")):
        return None
    try:
        obj = json.loads(s)
    except json.JSONDecodeError:
        return None
    if (isinstance(obj, dict) and isinstance(obj.get("arguments"), dict)
            and obj.get("name") in (None, "finish")):
        obj = obj["arguments"]
    if not isinstance(obj, dict) or not isinstance(obj.get("summary"), str):
        return None
    return {"summary": obj["summary"], "bulgular": obj.get("bulgular")}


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
