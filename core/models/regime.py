from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


MarketRegimeStr = Literal["BULL", "LATERAL", "BEAR"]

# Multiplicadores Kelly por régimen (FINSABER insight arXiv:2505.07078)
DEFAULT_MULTIPLIERS: dict[str, float] = {
    "BULL": 1.0,
    "LATERAL": 0.75,
    "BEAR": 0.40,
}


class RegimeMultipliers(BaseModel):
    """Multiplicadores Kelly ajustables por régimen de mercado."""

    bull: float = Field(default=1.0, ge=0.0, le=1.0)
    lateral: float = Field(default=0.75, ge=0.0, le=1.0)
    bear: float = Field(default=0.40, ge=0.0, le=1.0)

    def get(self, regime: MarketRegimeStr) -> float:
        return {"BULL": self.bull, "LATERAL": self.lateral, "BEAR": self.bear}[regime]


class RegimeState(BaseModel):
    """Estado del régimen de mercado detectado para un ciclo."""

    regime: MarketRegimeStr
    multiplier: float = Field(ge=0.0, le=1.0)
    return_20d: float | None = None        # retorno 20 días del activo de referencia
    volatility_20d: float | None = None    # volatilidad 20 días
    price_vs_sma: float | None = None      # precio actual / SMA20 - 1
    confidence: float = Field(default=1.0, ge=0.0, le=1.0)
    detected_at: datetime = Field(default_factory=datetime.utcnow)
    notes: str = ""
