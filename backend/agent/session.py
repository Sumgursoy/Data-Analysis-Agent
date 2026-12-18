"""Agent'ın çalışma bağlamı — bir kullanıcının kendi alanı.

Session; kataloğu, kernel'ı, sohbet geçmişini ve trace kaydını bir arada
tutar. Tool handler'larının ilk parametresi hep bu nesnedir: hangi
container'a kod göndereceğini, hangi kataloğu okuyacağını buradan bilir.
"""

from __future__ import annotations

import json
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from backend import config
from backend.gateway.butce import Butce
from backend.gateway.kasa import Kasa
from backend.ingest.catalog import Catalog
from backend.sandbox.base import PipeKernel
from backend.sandbox.manager import manager

log = logging.getLogger(__name__)

# Tool çıktılarının başına konan etiket — bkz. AgentSession.yeni_kaynak.
_KAYNAK_ETIKETI = re.compile(r"\s*\[kaynak:\s*a\d+\]", re.IGNORECASE)


def etiketleri_temizle(metin: str) -> str:
    """Kullanıcıya gidecek metinden [kaynak: aN] etiketlerini siler.

    Etiket modelin İÇ kullanımı için (bulgunun kaynağını göstersin diye).
    ÖLÇÜLDÜ: ilk eval koşusunda model bir cevabın sonuna "[kaynak: a3]"
    yazdı — kullanıcı anlamsız bir etiket görüyordu.
    """
    return _KAYNAK_ETIKETI.sub("", metin or "").strip()


class AgentSession:
    def __init__(self, session_id: str):
        self.id = session_id
        self.dir: Path = config.session_dir(session_id)
        self.catalog = Catalog(session_id)
        self.history: list[dict[str, Any]] = []
        self.finished: bool = False
        self.final_summary: str = ""
        # finish'in yapılandırılmış bulguları (bkz. agent/bulgular.py).
        self.final_bulgular: list[dict[str, Any]] = []
        self.bulgu_red_sayisi: int = 0
        self.bulgular_gecersiz: bool = False
        # Tool çıktılarına verilen kısa etiket sayacı: [kaynak: a1], a2, …
        # Model bulgunun hangi çıktıdan geldiğini bununla belirtir. API'nin
        # tool call id'leri modelin bağlamında güvenilir görünmüyor.
        self.kaynak_sayaci: int = 0
        # AI Gateway (bkz. backend/gateway/): takma ad kasası ve harcama
        # tavanı OTURUMA bağlı — turlar arasında aynı kişi aynı takma adı alır.
        self.kasa = Kasa()
        self.butce = Butce()

    def yeni_tur(self) -> None:
        """Her kullanıcı mesajında tur-başı durumunu sıfırla."""
        self.finished = False
        self.final_summary = ""
        self.final_bulgular = []
        self.bulgu_red_sayisi = 0
        self.bulgular_gecersiz = False
        self.butce.yeni_tur()

    def yeni_kaynak(self) -> str:
        self.kaynak_sayaci += 1
        return f"a{self.kaynak_sayaci}"

    async def kernel(self) -> PipeKernel:
        return await manager.get(self.id)

    # ── trace ──────────────────────────────────────────────────

    @property
    def trace_path(self) -> Path:
        return self.dir / "trace.jsonl"

    def trace(self, kind: str, **alanlar: Any) -> None:
        """Her adımı diske yaz. .ipynb export'unun tek kaynağı budur.

        Faz 7'de notebook üretimi bu dosyadan okunacak — sonradan
        çalışan kodu geri toplamak imkânsıza yakın, o yüzden baştan yazıyoruz.
        """
        kayit = {
            "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "type": kind,
            **alanlar,
        }
        try:
            with self.trace_path.open("a", encoding="utf-8") as f:
                f.write(json.dumps(kayit, ensure_ascii=False, default=str) + "\n")
        except OSError:
            log.exception("trace yazılamadı (session=%s)", self.id)

    def read_trace(self) -> list[dict[str, Any]]:
        if not self.trace_path.exists():
            return []
        kayitlar = []
        for satir in self.trace_path.read_text(encoding="utf-8").splitlines():
            satir = satir.strip()
            if not satir:
                continue
            try:
                kayitlar.append(json.loads(satir))
            except json.JSONDecodeError:
                continue
        return kayitlar
