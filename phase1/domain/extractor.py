"""Domain Entity Extractor — infiere qué datos son relevantes para un mercado.

Responsabilidad única: dado un mercado y su dominio, usar el LLM para
determinar qué entidades/series/activos pedir a las APIs externas.

No hace I/O con APIs externas — solo razona sobre la pregunta del mercado.
Costo: ~50-100 tokens por llamada (chat_fast_json).
"""
from __future__ import annotations

import logging

from core.models.domain import SportsEntities, MacroEntities, CryptoEntities
from infrastructure.llm.client import chat_fast_json
from phase1.domain.router import DomainType

logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Prompts de extracción — minimalistas, sin ejemplos sesgados
# ---------------------------------------------------------------------------

_SPORTS_SYSTEM = """\
You are a sports market analyzer. Given a prediction market question, extract the key entities needed to fetch relevant sports data.

Respond with ONLY valid JSON matching this schema:
{
  "teams": ["team or athlete name 1", "team or athlete name 2"],
  "competition": "competition name or null",
  "is_football": true or false,
  "is_nba": true or false,
  "rationale": "one sentence explanation"
}

Rules:
- "is_football" means association football (soccer), NOT American football
- "is_nba" means NBA basketball (regular season, playoffs, or NBA-specific awards/records)
- Only one of is_football or is_nba can be true — they are mutually exclusive
- Include only entities directly involved in the market outcome
- Use the most searchable form of each name (e.g. "Los Angeles Lakers" not "LAL", "FC Barcelona" not "Barca")
- If no specific teams can be identified, return empty teams list
"""

_MACRO_SYSTEM = """\
You are a macroeconomic market analyzer. Given a prediction market question, identify which FRED economic series are most relevant to determine the outcome.

Available FRED series:
- CPIAUCSL: CPI All Urban Consumers (inflation)
- FEDFUNDS: Federal Funds Rate (Fed policy)
- UNRATE: Unemployment Rate
- GDP: Real Gross Domestic Product
- T10YIE: 10-Year Breakeven Inflation Rate
- DGS10: 10-Year Treasury Constant Maturity Rate
- VIXCLS: CBOE Volatility Index (VIX)

Respond with ONLY valid JSON matching this schema:
{
  "series_ids": ["SERIES_ID_1", "SERIES_ID_2"],
  "rationale": "one sentence explanation of why these series are relevant"
}

Rules:
- Select ONLY the series directly relevant to the market outcome
- Minimum 1, maximum 3 series
- Do not include series that are only loosely related
"""

_CRYPTO_SYSTEM = """\
You are a crypto market analyzer. Given a prediction market question, identify which cryptocurrency assets are directly relevant to determine the outcome.

Available CoinGecko asset IDs:
- bitcoin (BTC)
- ethereum (ETH)
- solana (SOL)
- ripple (XRP)
- cardano (ADA)
- avalanche-2 (AVAX)
- polkadot (DOT)

Respond with ONLY valid JSON matching this schema:
{
  "assets": ["asset_id_1", "asset_id_2"],
  "rationale": "one sentence explanation of why these assets are relevant"
}

Rules:
- Include ONLY assets directly mentioned or implied by the market
- If the market is about the broader crypto market, include bitcoin as proxy
- Maximum 3 assets
"""

# ---------------------------------------------------------------------------
# Funciones públicas de extracción
# ---------------------------------------------------------------------------

async def extract_sports_entities(question: str) -> SportsEntities:
    """Extrae equipos, atletas y competición relevantes para un mercado deportivo."""
    messages = [
        {"role": "system", "content": _SPORTS_SYSTEM},
        {"role": "user", "content": f"Market question: {question}"},
    ]
    try:
        parsed = await chat_fast_json(messages, schema=SportsEntities, temperature=0.1)
        result = SportsEntities(**parsed)
        logger.info(
            "Sports extractor | teams=%s | competition=%s | is_football=%s",
            result.teams, result.competition, result.is_football,
        )
        return result
    except Exception as e:
        logger.warning("Sports extractor failed: %s — returning empty entities", e)
        return SportsEntities()


async def extract_macro_entities(question: str) -> MacroEntities:
    """Infiere qué series FRED son relevantes para un mercado macroeconómico."""
    messages = [
        {"role": "system", "content": _MACRO_SYSTEM},
        {"role": "user", "content": f"Market question: {question}"},
    ]
    try:
        parsed = await chat_fast_json(messages, schema=MacroEntities, temperature=0.1)
        result = MacroEntities(**parsed)
        logger.info(
            "Macro extractor | series=%s | rationale=%s",
            result.series_ids, result.rationale[:80],
        )
        return result
    except Exception as e:
        logger.warning("Macro extractor failed: %s — returning default series", e)
        # Fallback seguro: las tres series más generales
        from config.constants import FRED_SERIES_CPI, FRED_SERIES_FED_FUNDS, FRED_SERIES_UNEMPLOYMENT
        return MacroEntities(
            series_ids=[FRED_SERIES_CPI, FRED_SERIES_FED_FUNDS, FRED_SERIES_UNEMPLOYMENT],
            rationale="Fallback: default macro series (extractor failed)",
        )


async def extract_crypto_entities(question: str) -> CryptoEntities:
    """Infiere qué activos crypto son relevantes para un mercado."""
    messages = [
        {"role": "system", "content": _CRYPTO_SYSTEM},
        {"role": "user", "content": f"Market question: {question}"},
    ]
    try:
        parsed = await chat_fast_json(messages, schema=CryptoEntities, temperature=0.1)
        result = CryptoEntities(**parsed)
        logger.info(
            "Crypto extractor | assets=%s | rationale=%s",
            result.assets, result.rationale[:80],
        )
        return result
    except Exception as e:
        logger.warning("Crypto extractor failed: %s — defaulting to bitcoin", e)
        return CryptoEntities(assets=["bitcoin"], rationale="Fallback: default to bitcoin")
