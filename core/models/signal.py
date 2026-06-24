from __future__ import annotations

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field


Action = Literal["YES", "NO", "WAIT"]
MarketRegimeStr = Literal["BULL", "LATERAL", "BEAR"]


class Signal(BaseModel):
    """Output de Fase 1: señal de decisión producida por el Trader."""

    market_id: str           # token_id del outcome YES
    no_token_id: str = ""    # token_id del outcome NO
    action: Action
    confidence: float = Field(ge=0.0, le=1.0)
    estimated_probability: float = Field(ge=0.0, le=1.0)
    market_probability: float = Field(ge=0.0, le=1.0)
    regime: MarketRegimeStr
    temporal_urgency: float = Field(ge=0.0, le=1.0)
    reasoning: str
    alerts: list[str] = Field(default_factory=list)
    created_at: datetime = Field(default_factory=datetime.utcnow)

    @property
    def edge(self) -> float:
        """Edge sobre la acción tomada (siempre positivo si hay ventaja real).

        - YES: edge = estimated_probability - market_probability
        - NO:  edge = (1 - estimated_probability) - (1 - market_probability)
               = market_probability - estimated_probability
        - WAIT: edge = 0

        El Kelly Criterion necesita el edge de la posición tomada,
        no el edge relativo a YES. Un edge negativo indica mala apuesta.
        """
        if self.action == "YES":
            return self.estimated_probability - self.market_probability
        if self.action == "NO":
            return self.market_probability - self.estimated_probability
        return 0.0


class SignalOutput(BaseModel):
    """Wrapper de señal con metadata de ciclo para trazabilidad."""

    cycle_id: str
    signal: Signal
    analyst_summaries: dict[str, str] = Field(default_factory=dict)
    debate_rounds: int = 0
    total_tokens_used: int = 0
    processing_time_ms: int = 0
