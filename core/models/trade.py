from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


OrderType = Literal["LIMIT_GTC", "LIMIT_GTD", "MARKET_FOK"]
TradeResultStr = Literal["WIN", "LOSS", "VOID", "PENDING"]
ExecutionStatus = Literal["EXECUTED", "ABORTED", "PARTIAL"]


class Trade(BaseModel):
    """Registro de una orden enviada al mercado (output Fase 2)."""

    trade_id: str  # SHA-256
    cycle_id: str
    market_id: str        # token_id del outcome negociado (YES token o NO token)
    condition_id: str = ""  # token_id_YES — identificador del mercado como evento
    action: Literal["YES", "NO"]
    order_type: OrderType
    entry_price: float = Field(ge=0.0, le=1.0)
    sizing_usdc: float = Field(gt=0.0)
    kelly_f: float = Field(ge=0.0, le=1.0)
    fees_paid: float = Field(ge=0.0)
    status: ExecutionStatus
    abort_reason: str | None = None
    shock_guard_triggered: bool = False
    estimated_probability: float | None = None  # prob estimada por Fase 1 — base para Kelly exit
    domain: str = "default"                     # categoría Le (2026): Politics/Sports/Crypto/Finance/default
    resolution_date: datetime | None = None     # fecha de resolución — para calcular hours_remaining en monitor
    market_question: str = ""                   # pregunta del mercado — necesaria para re-análisis en recovery
    timestamp_entry: datetime = Field(default_factory=datetime.utcnow)


class TradeResult(BaseModel):
    """Resultado de un trade tras resolución del contrato."""

    trade_id: str
    market_id: str
    result: TradeResultStr
    resolution_price: float = Field(ge=0.0, le=1.0)
    pnl_gross: float
    pnl_net: float  # descontando fees
    fees_total: float
    timestamp_resolution: datetime


class TradeRecord(BaseModel):
    """Combinación de Trade + TradeResult para Fase 3 y auditoría."""

    trade: Trade
    result: TradeResult | None = None  # None mientras sigue abierto

    @property
    def is_resolved(self) -> bool:
        return self.result is not None

    @property
    def binary_outcome(self) -> int | None:
        """1 si ganado, 0 si perdido, None si no resuelto."""
        if self.result is None:
            return None
        return 1 if self.result.result == "WIN" else 0
