from __future__ import annotations

from pydantic import BaseModel, Field


class ResearcherOutput(BaseModel):
    """Output estructurado de Bull/Bear Researcher.

    Formato conciso que reemplaza los ensayos de texto libre.
    Fuerza al LLM a comprometerse con números y argumentos cortos.

    evidence_cited: cada claim numérico o estadístico debe referenciar
    explícitamente la sección del contexto de la que proviene.
    Si está vacío, el Trader penaliza la confianza automáticamente.
    """

    estimated_probability: float = Field(ge=0.0, le=1.0)
    confidence: float = Field(ge=0.0, le=1.0)
    core_thesis: str = Field(max_length=300)
    key_catalysts: list[str] = Field(max_length=5)
    weakest_assumption: str = Field(max_length=200)
    evidence_cited: list[str] = Field(
        default_factory=list,
        description="References to specific sections of the provided context. Empty = hallucination risk.",
    )


class DevilAdvocateOutput(BaseModel):
    """Output estructurado del Devil's Advocate."""

    invalidated_premises: list[str] = Field(max_length=5)
    hallucination_flags: list[str] = Field(
        default_factory=list,
        description="Claims made by Bull or Bear that have no basis in the provided context.",
    )
    consensus_risk: str = Field(max_length=200)
    adjusted_probability: float = Field(ge=0.0, le=1.0)
    adjusted_confidence: float = Field(ge=0.0, le=1.0)
    recommendation: str = Field(max_length=200)
