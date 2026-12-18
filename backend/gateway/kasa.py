"""Takma ad kasası — gerçek değer ↔ [TCKN_1].

Kargo benzetmesi: dışarıdaki taşıyıcıya (LLM) paketin üstündeki isim yerine
takip numarası verilir; numaranın kime ait olduğu yalnız bizim defterde.

Kurallar:
  - Aynı değer (farklı yazımı da) HER ZAMAN aynı takma adı alır. Bu yüzden
    gateway her çağrıda tüm geçmişi baştan maskeleyebilir; sonuç tutarlıdır.
  - Kasa oturuma bağlıdır (AgentSession.kasa): turlar arasında korunur,
    oturumlar arasında paylaşılmaz.
  - Açarken (geri çevirirken) ilk görülen yazım döner.
"""

from __future__ import annotations

import copy
import json
import re
from collections import Counter
from typing import Any

from backend.gateway import pii

_TAKMA_AD = re.compile(r"\[(" + "|".join(pii.TURLER) + r")_(\d+)\]")


class Kasa:
    def __init__(self) -> None:
        self._ileri: dict[tuple[str, str], str] = {}   # (tur, anahtar) → "[TCKN_1]"
        self._geri: dict[str, str] = {}                # "[TCKN_1]" → ilk görülen yazım
        self._sayac: Counter[str] = Counter()
        self.kismi = 0   # kırpılmış değer işareti kaç kez kondu (çağrılar boyunca)

    # ── tek değer ──────────────────────────────────────────────

    def takma_ad(self, tur: str, deger: str) -> str:
        if tur.endswith(pii.KISMI_EK):
            # Kırpılmış değer: geri çevrilmez, numaralanmaz, sayılmaz.
            self.kismi += 1
            return f"[{tur}]"
        k = (tur, pii.anahtar(tur, deger))
        ad = self._ileri.get(k)
        if ad is None:
            self._sayac[tur] += 1
            ad = f"[{tur}_{self._sayac[tur]}]"
            self._ileri[k] = ad
            self._geri[ad] = deger
        return ad

    @property
    def sayilar(self) -> dict[str, int]:
        """Tür başına kaç FARKLI değer maskelendi (oturum boyunca)."""
        return dict(self._sayac)

    @property
    def toplam(self) -> int:
        return sum(self._sayac.values())

    # ── metin ──────────────────────────────────────────────────

    def maskele(self, metin: str) -> tuple[str, int]:
        """Metindeki kişisel verileri takma adla değiştirir. Döner: (metin, kaç yer)."""
        bulgular = pii.bul(metin)
        if not bulgular:
            return metin, 0
        parcalar, onceki = [], 0
        for b in bulgular:
            parcalar += [metin[onceki:b.bas], self.takma_ad(b.tur, b.deger)]
            onceki = b.son
        parcalar.append(metin[onceki:])
        return "".join(parcalar), len(bulgular)

    def ac(self, metin: str) -> str:
        """Takma adları gerçek değere çevirir. Bilinmeyen takma ad olduğu gibi kalır."""
        if not metin or "[" not in metin:
            return metin
        return _TAKMA_AD.sub(lambda m: self._geri.get(m.group(0), m.group(0)), metin)

    def ac_derin(self, obj: Any) -> Any:
        """dict/list içindeki tüm metinleri açar (araç argümanları için)."""
        if isinstance(obj, str):
            return self.ac(obj)
        if isinstance(obj, list):
            return [self.ac_derin(x) for x in obj]
        if isinstance(obj, dict):
            return {k: self.ac_derin(v) for k, v in obj.items()}
        return obj

    # ── mesaj listesi ──────────────────────────────────────────

    def mesajlari_maskele(self, mesajlar: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], int]:
        """Modele gidecek mesajların MASKELİ KOPYASI. Asıl liste değişmez.

        Kapsam: her rolün metni (system dahil — şema kartında örnek değerler
        var) ve asistanın geçmişteki araç argümanları.
        """
        kopya = copy.deepcopy(mesajlar)
        toplam = 0
        for m in kopya:
            icerik = m.get("content")
            if isinstance(icerik, str):
                m["content"], n = self.maskele(icerik)
                toplam += n
            elif isinstance(icerik, list):  # çok parçalı içerik
                for parca in icerik:
                    if isinstance(parca, dict) and isinstance(parca.get("text"), str):
                        parca["text"], n = self.maskele(parca["text"])
                        toplam += n
            for tc in m.get("tool_calls") or []:
                fn = tc.get("function") or {}
                if isinstance(fn.get("arguments"), str):
                    fn["arguments"], n = self.maskele(fn["arguments"])
                    toplam += n
        return kopya, toplam

    def ham_mesaji_ac(self, ham: dict[str, Any] | None) -> dict[str, Any] | None:
        """Modelin ham mesajını (geçmişe eklenecek) açar."""
        if not ham:
            return ham
        ham = copy.deepcopy(ham)
        if isinstance(ham.get("content"), str):
            ham["content"] = self.ac(ham["content"])
        for tc in ham.get("tool_calls") or []:
            fn = tc.get("function") or {}
            if isinstance(fn.get("arguments"), str):
                fn["arguments"] = self.ac(fn["arguments"])
        return ham


def json_metni(obj: Any) -> str:
    """Sızıntı taraması için: mesaj listesini tek metne çevirir."""
    return json.dumps(obj, ensure_ascii=False, default=str)
