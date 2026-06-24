"""Modelos de datos para Fase 0 — Market Scanner."""
from __future__ import annotations

from datetime import datetime, UTC
from enum import Enum

from pydantic import BaseModel, Field


class ScannerMode(str, Enum):
    VOLATILITY = "volatility"
    THETA = "theta"
    BOTH = "both"          # top N/2 volatility + top N/2 theta en paralelo


class MarketCandidate(BaseModel):
    """Mercado que pasó filtros duros y fue seleccionado para Fase 1."""

    market_id: str           # token_id del outcome YES
    no_token_id: str = ""    # token_id del outcome NO (necesario para apostar NO)
    question: str
    yes_price: float = Field(ge=0.0, le=1.0)
    volume_24h: float
    liquidity: float
    spread: float
    days_to_resolution: float
    score: float                          # score de selección (mayor = mejor)
    mode: ScannerMode                     # modo que generó este candidato
    tags: list[str] = Field(default_factory=list)  # tags de Polymarket
    scanned_at: datetime = Field(default_factory=lambda: datetime.now(UTC))


class QueueStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    DONE = "done"
    FAILED = "failed"
