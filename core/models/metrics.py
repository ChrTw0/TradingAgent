from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field


class BrierScore(BaseModel):
    """Brier Score calculado para un trade individual."""

    trade_id: str
    estimated_probability: float = Field(ge=0.0, le=1.0)
    binary_outcome: int          # 1 = WIN, 0 = LOSS
    score: float = Field(ge=0.0, le=1.0)  # (p - o)^2
    calculated_at: datetime = Field(default_factory=datetime.utcnow)

    @classmethod
    def compute(cls, trade_id: str, estimated_probability: float, binary_outcome: int) -> "BrierScore":
        score = (estimated_probability - binary_outcome) ** 2
        return cls(
            trade_id=trade_id,
            estimated_probability=estimated_probability,
            binary_outcome=binary_outcome,
            score=score,
        )


class CalibrationBucket(BaseModel):
    """Un bucket del histograma de calibración rolling."""

    lower: float  # 0.50, 0.60, 0.70, 0.80, 0.90
    upper: float  # 0.60, 0.70, 0.80, 0.90, 1.00
    n_trades: int = 0
    n_correct: int = 0
    avg_brier: float | None = None

    @property
    def win_rate(self) -> float | None:
        if self.n_trades == 0:
            return None
        return self.n_correct / self.n_trades

    @property
    def calibration_error(self) -> float | None:
        """Diferencia entre confianza media del bucket y win rate real."""
        if self.win_rate is None:
            return None
        mid = (self.lower + self.upper) / 2
        return mid - self.win_rate


class SharpeResult(BaseModel):
    """Métricas de portafolio calculadas sobre una ventana de trades."""

    window_trades: int
    sharpe_ratio: float | None = None
    max_drawdown: float | None = None
    win_rate: float | None = None
    profit_factor: float | None = None
    avg_brier_score: float | None = None
    calculated_at: datetime = Field(default_factory=datetime.utcnow)
