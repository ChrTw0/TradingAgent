from __future__ import annotations

from typing import Annotated
import operator

from pydantic import BaseModel, Field

from core.models.market import Market
from core.models.regime import RegimeState
from core.models.memory import WeightedHeuristic
from core.models.signal import Signal


class AgentState(BaseModel):
    """Estado compartido entre todos los nodos del grafo LangGraph (Fase 1).

    LangGraph requiere que los campos que acumulan información usen
    Annotated con un reducer (operator.add) para merges correctos.
    """

    # --- Input del ciclo ---
    market: Market | None = None
    cycle_id: str = ""

    # --- Contexto externo inyectado antes del grafo ---
    regime: RegimeState | None = None
    top_experiences: list[str] = Field(default_factory=list)   # snippets RAG
    active_guidelines: list[WeightedHeuristic] = Field(default_factory=list)
    brier_score_rolling: float | None = None
    system_facts: str = ""  # [SYSTEM FACT] inyectado por domain enricher (APIs externas)
    resolution_rules: str = ""  # normas de resolución del contrato (Gamma API)

    # --- Outputs de cada analista (acumulados) ---
    news_summary: str = ""
    sentiment_summary: str = ""
    market_analysis: str = ""
    time_decay_summary: str = ""

    # --- Gatekeeper ---
    gate_passed: bool = True  # False → short-circuit, skip debate

    # --- Debate adversarial ---
    bull_argument: str = ""
    bear_argument: str = ""
    devil_critique: str = ""
    debate_round: int = 0

    # --- Decisión final ---
    signal: Signal | None = None

    # --- Alertas acumuladas de cualquier agente ---
    alerts: Annotated[list[str], operator.add] = Field(default_factory=list)

    # --- Metadata de trazabilidad ---
    total_tokens: int = 0
    errors: Annotated[list[str], operator.add] = Field(default_factory=list)
