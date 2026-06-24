from __future__ import annotations

from datetime import datetime, UTC
from typing import Literal

from pydantic import BaseModel, Field


MarketRegimeStr = Literal["BULL", "LATERAL", "BEAR"]

# Tasas de aprendizaje Live-Evo (arXiv:2602.02369)
ALPHA = 0.15  # tasa de refuerzo al ganar
BETA = 0.20   # tasa de decaimiento al perder
PURGE_THRESHOLD = 0.10  # peso mínimo antes de purgar
MIN_APPLICATIONS_TO_PURGE = 5


class Experience(BaseModel):
    """Un trade pasado almacenado en el Experience Bank para RAG."""

    trade_id: str
    market_id: str
    regime: MarketRegimeStr
    semantic_summary: str       # resumen semántico de la situación
    reasoning_snippet: str      # fragmento clave del razonamiento Fase 1
    embedding: list[float] = Field(default_factory=list)  # nomic-embed
    outcome: int                # 1 = WIN, 0 = LOSS
    brier_score: float = Field(ge=0.0, le=1.0)
    confidence_weight: float = Field(default=0.5, ge=0.0, le=1.0)
    created_at: datetime = Field(default_factory=datetime.utcnow)

    def reinforce(self) -> None:
        """Aumenta peso si el trade fue correcto (Live-Evo α)."""
        self.confidence_weight = min(1.0, self.confidence_weight + ALPHA * (1 - self.confidence_weight))

    def decay(self) -> None:
        """Reduce peso si el trade fue incorrecto (Live-Evo β)."""
        self.confidence_weight = max(0.0, self.confidence_weight - BETA * self.confidence_weight)


class Guideline(BaseModel):
    """Heurística aprendida almacenada en el Meta-Guideline Bank."""

    guideline_id: str
    text: str                   # descripción en lenguaje natural
    embedding: list[float] = Field(default_factory=list)
    weight: float = Field(default=0.5, ge=0.0, le=1.0)
    n_applications: int = 0
    n_correct: int = 0
    regime_context: MarketRegimeStr | None = None
    created_at: datetime = Field(default_factory=datetime.utcnow)
    last_updated: datetime = Field(default_factory=datetime.utcnow)

    @property
    def accuracy(self) -> float | None:
        if self.n_applications == 0:
            return None
        return self.n_correct / self.n_applications

    @property
    def should_purge(self) -> bool:
        return self.weight < PURGE_THRESHOLD and self.n_applications >= MIN_APPLICATIONS_TO_PURGE

    def reinforce(self) -> None:
        self.weight = min(1.0, self.weight + ALPHA * (1 - self.weight))
        self.n_correct += 1
        self.n_applications += 1
        self.last_updated = datetime.now(UTC)

    def decay(self) -> None:
        self.weight = max(0.0, self.weight - BETA * self.weight)
        self.n_applications += 1
        self.last_updated = datetime.now(UTC)


class WeightedHeuristic(BaseModel):
    """Vista ligera de Guideline para inyectar en el contexto de Fase 1."""

    guideline_id: str
    text: str
    weight: float
    accuracy: float | None = None
