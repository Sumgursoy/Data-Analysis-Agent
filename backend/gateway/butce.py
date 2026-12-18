"""Harcama tavanı — tur ve oturum başına.

Adım sınırı (MAX_ITERATIONS) sonsuz döngüyü durdurur ama parayı ölçmez:
25 adımın her biri büyük bir tablo okursa fatura kabarır. Burada token
(her zaman bilinir) ve USD (fiyat biliniyorsa) tutulur.

Anlam: tavan "bir SONRAKİ çağrıyı başlatma" demek. Bir çağrının ne kadar
tutacağı önceden bilinmez; bu yüzden son çağrı tavanı biraz aşabilir.
"""

from __future__ import annotations

from backend import config
from backend.agent.llm import LLMError, Usage


class ButceAsildi(LLMError):
    """Tavan doldu — kullanıcıya söylenir, tur düzgünce kapanır (ölümcül değil)."""


class Butce:
    def __init__(
        self,
        tur_token: int | None = None,
        oturum_token: int | None = None,
        tur_usd: float | None = None,
    ) -> None:
        self.tur_token_tavani = tur_token if tur_token is not None else config.BUTCE_TUR_TOKEN
        self.oturum_token_tavani = (
            oturum_token if oturum_token is not None else config.BUTCE_OTURUM_TOKEN
        )
        self.tur_usd_tavani = tur_usd if tur_usd is not None else config.BUTCE_TUR_USD
        self.oturum_token = 0
        self.oturum_usd: float | None = 0.0
        self.yeni_tur()

    def yeni_tur(self) -> None:
        self.tur_token = 0
        self.tur_usd: float | None = 0.0

    def kontrol(self) -> None:
        """Çağrıdan ÖNCE: tavan dolduysa ButceAsildi."""
        if self.tur_token_tavani and self.tur_token >= self.tur_token_tavani:
            raise ButceAsildi(
                f"Bu soru için token bütçesi doldu ({self.tur_token:,} / "
                f"{self.tur_token_tavani:,}). Soruyu daraltarak tekrar sorabilirsin."
                .replace(",", ".")
            )
        if self.oturum_token_tavani and self.oturum_token >= self.oturum_token_tavani:
            raise ButceAsildi(
                f"Bu oturumun token bütçesi doldu ({self.oturum_token:,} / "
                f"{self.oturum_token_tavani:,}). Yeni bir oturum açabilirsin."
                .replace(",", ".")
            )
        if (self.tur_usd_tavani and self.tur_usd is not None
                and self.tur_usd >= self.tur_usd_tavani):
            raise ButceAsildi(
                f"Bu soru için harcama tavanı doldu (${self.tur_usd:.3f} / "
                f"${self.tur_usd_tavani:.2f})."
            )

    def ekle(self, model: str, usage: Usage) -> None:
        """Çağrıdan SONRA: kullanımı yaz. Fiyat bilinmiyorsa USD None olur."""
        n = usage.input_tokens + usage.output_tokens
        self.tur_token += n
        self.oturum_token += n
        usd = config.maliyet_usd(model, usage.input_tokens, usage.output_tokens)
        if usd is None:
            self.tur_usd = self.oturum_usd = None
        else:
            if self.tur_usd is not None:
                self.tur_usd += usd
            if self.oturum_usd is not None:
                self.oturum_usd += usd

    def ozet(self) -> dict:
        return {
            "tur_token": self.tur_token,
            "oturum_token": self.oturum_token,
            "tur_usd": None if self.tur_usd is None else round(self.tur_usd, 5),
        }
