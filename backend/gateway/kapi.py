"""Kapı — LLMBackend'i saran tek geçiş noktası.

    giden:  bütçe kontrolü → mesajların MASKELİ KOPYASI → dış model
    gelen:  metin + araç argümanları + ham mesaj AÇILIR → kullanım bütçeye

Döngü (agent/loop.py) bunu sıradan bir backend gibi görür; döngünün kendi
mesaj listesi gerçek değerleri tutar ve hiç değişmez. Araçlar (SQL,
Python) gerçek değerlerle çalışır — hesap şirket içinde kalır.

Neden döngüde değil de burada: dış modele giden HER yol complete()'ten
geçiyor. Tek kapı olunca "şu yolu unuttuk" diye bir sızıntı kalmaz.
"""

from __future__ import annotations

import logging
from dataclasses import replace
from typing import TYPE_CHECKING, Any

from backend.agent.llm import LLMBackend, LLMResult, ToolCall

if TYPE_CHECKING:
    from backend.agent.session import AgentSession

log = logging.getLogger(__name__)


class GatewayBackend:
    def __init__(self, ic: LLMBackend, session: AgentSession):
        self._ic = ic
        self._session = session
        # Bu turda kaç yer maskelendi (aynı değer her çağrıda yeniden sayılır;
        # anlamlı sayı oturum boyunca kaç FARKLI değer: session.kasa.sayilar).
        self.son_maskelenen = 0

    @property
    def model(self) -> str:
        return getattr(self._ic, "model", "")

    @property
    def ic(self) -> LLMBackend:
        return self._ic

    async def complete(
        self, messages: list[dict[str, Any]], tools: list[dict[str, Any]] | None = None
    ) -> LLMResult:
        kasa, butce = self._session.kasa, self._session.butce
        butce.kontrol()

        maskeli, n = kasa.mesajlari_maskele(messages)
        self.son_maskelenen = n

        sonuc = await self._ic.complete(maskeli, tools=tools)
        butce.ekle(self.model, sonuc.usage)

        return replace(
            sonuc,
            text=kasa.ac(sonuc.text),
            tool_calls=[
                ToolCall(id=c.id, name=c.name, arguments=kasa.ac_derin(c.arguments))
                for c in sonuc.tool_calls
            ],
            raw_message=kasa.ham_mesaji_ac(sonuc.raw_message),
        )


def sar(backend: LLMBackend, session: AgentSession) -> LLMBackend:
    """Backend'i kapıyla sarar. Zaten sarılıysa olduğu gibi döner."""
    if isinstance(backend, GatewayBackend):
        return backend
    return GatewayBackend(backend, session)
