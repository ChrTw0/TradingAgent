from __future__ import annotations

from datetime import datetime, UTC

from pydantic import BaseModel, Field


class OrderBook(BaseModel):
    """Snapshot del order book de un contrato Polymarket."""

    market_id: str
    best_bid: float = Field(ge=0.0, le=1.0)
    best_ask: float = Field(ge=0.0, le=1.0)
    bid_depth_usdc: float = Field(ge=0.0)
    ask_depth_usdc: float = Field(ge=0.0)
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @property
    def spread(self) -> float:
        return self.best_ask - self.best_bid

    @property
    def mid_price(self) -> float:
        return (self.best_bid + self.best_ask) / 2

    @property
    def total_liquidity_usdc(self) -> float:
        return self.bid_depth_usdc + self.ask_depth_usdc


class TopHolder(BaseModel):
    """Datos de un top holder (whale) en un mercado."""

    address: str
    position_usdc: float
    direction: str  # "YES" | "NO"
    historical_pnl: float | None = None
    is_profitable_whale: bool = False  # whale con PnL > umbral


class Market(BaseModel):
    """Datos completos de un mercado de Polymarket para análisis."""

    market_id: str           # token_id del outcome YES
    no_token_id: str = ""    # token_id del outcome NO
    question: str
    category: str
    resolution_date: datetime
    current_price_yes: float = Field(ge=0.0, le=1.0)
    volume_24h_usdc: float = Field(ge=0.0)
    volume_7d_usdc: float = Field(ge=0.0)
    spread: float = Field(default=0.0, ge=0.0)     # spread bid-ask del order book (0.0 = desconocido)
    tags: list[str] = Field(default_factory=list)  # tags de Polymarket (ej. ["Sports", "Soccer"])
    order_book: OrderBook | None = None
    top_holders: list[TopHolder] = Field(default_factory=list)
    is_active: bool = True
    fetched_at: datetime = Field(default_factory=lambda: datetime.now(UTC))

    @property
    def days_to_resolution(self) -> float:
        delta = self.resolution_date - datetime.now(UTC)
        return max(0.0, delta.total_seconds() / 86400)

    @property
    def implied_probability(self) -> float:
        return self.current_price_yes
