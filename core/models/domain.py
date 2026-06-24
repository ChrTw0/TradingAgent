"""Modelos de entidades extraídas por el Domain Extractor.

Cada dominio tiene su propio modelo con los datos relevantes que
el LLM identificó como necesarios para enriquecer el contexto.
"""
from __future__ import annotations

from pydantic import BaseModel, Field


class SportsEntities(BaseModel):
    """Entidades relevantes para mercados deportivos."""

    teams: list[str] = Field(
        default_factory=list,
        description="Team or athlete names involved in the market.",
    )
    competition: str | None = Field(
        default=None,
        description="Competition or tournament name (e.g. 'Champions League', 'NBA Finals').",
    )
    is_football: bool = Field(
        default=False,
        description="True if this is an association football (soccer) market.",
    )
    is_nba: bool = Field(
        default=False,
        description="True if this is an NBA basketball market.",
    )
    rationale: str = Field(
        default="",
        description="Brief explanation of why these entities were chosen.",
    )


class MacroEntities(BaseModel):
    """Entidades relevantes para mercados macroeconómicos."""

    series_ids: list[str] = Field(
        default_factory=list,
        description=(
            "FRED series IDs relevant to this market. "
            "Choose only the most relevant from: "
            "CPIAUCSL (CPI/inflation), FEDFUNDS (Fed Funds Rate), "
            "UNRATE (unemployment), GDP (real GDP), T10YIE (10y breakeven inflation), "
            "DGS10 (10y Treasury yield), VIXCLS (VIX volatility index)."
        ),
    )
    rationale: str = Field(
        default="",
        description="Brief explanation of why these series are relevant.",
    )


class CryptoEntities(BaseModel):
    """Entidades relevantes para mercados crypto."""

    assets: list[str] = Field(
        default_factory=list,
        description=(
            "CoinGecko asset IDs relevant to this market. "
            "Choose only the directly relevant assets from: "
            "bitcoin, ethereum, solana, ripple, cardano, avalanche-2, polkadot."
        ),
    )
    rationale: str = Field(
        default="",
        description="Brief explanation of why these assets were chosen.",
    )
