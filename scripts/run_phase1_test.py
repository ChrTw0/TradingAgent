"""Script de prueba para ejecutar Phase 1 completa con LLMs reales.

Uso:
    conda activate tradingagent
    cd proyecto
    python scripts/run_phase1_test.py

Requisitos:
    - .env configurado con GEMINI_API_KEY y modelos LLM
    - SearXNG corriendo en Docker (SEARXNG_URL en .env)
    - CoinGecko: acceso público, sin key
    - Polymarket CLOB: tools fallan gracefully sin API keys (TODO: configurar)
    - Vector store / RAG context: mockeado (no hay experiencias previas)
    - Regime detector: mockeado (sin acceso a CoinGecko historical aún)
"""
import asyncio
import logging
import sys
import os
from datetime import datetime, UTC, timedelta
from unittest.mock import AsyncMock, patch

# Asegurar que proyecto/ está en el path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.models.market import Market
from core.models.regime import RegimeState, RegimeMultipliers

# Configurar logging visible
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(name)-25s | %(levelname)-5s | %(message)s",
    datefmt="%H:%M:%S",
)
# Subir nivel de litellm para no saturar
logging.getLogger("litellm").setLevel(logging.WARNING)
logging.getLogger("httpx").setLevel(logging.WARNING)

logger = logging.getLogger("run_phase1")


def create_test_market() -> Market:
    """Crea un mercado de prueba realista.

    Resolución en 10 días → urgency ~0.74 → pasa el gatekeeper.
    Precio 0.62 → edge potencial 0.12 → pasa el gatekeeper.
    """
    return Market(
        market_id="test-btc-100k-2026",
        question="Will Bitcoin reach $100,000 before March 26, 2026?",
        category="Crypto",
        resolution_date=datetime(2026, 3, 26, tzinfo=UTC),
        current_price_yes=0.62,
        volume_24h_usdc=250_000.0,
        volume_7d_usdc=1_800_000.0,
        is_active=True,
    )


async def mock_build_rag_context(market):
    """Mock: retorna contexto RAG vacío (no hay experiencias previas)."""
    logger.info("RAG context: sin experiencias previas (primera ejecucion)")
    return [], []


async def mock_detect_regime(multipliers=None, market_question=None):
    """Mock: detecta régimen BULL para el test."""
    mults = multipliers or RegimeMultipliers()
    regime = RegimeState(regime="BULL", multiplier=mults.get("BULL"))
    logger.info("Regime detectado: %s (multiplier=%.2f)", regime.regime, regime.multiplier)
    return regime


async def main():
    market = create_test_market()

    logger.info("=" * 70)
    logger.info("PHASE 1 TEST — Debate Multi-Agente")
    logger.info("=" * 70)
    logger.info("Market: %s", market.question)
    logger.info("Price YES: %.2f | Days to resolution: %.1f",
                market.current_price_yes, market.days_to_resolution)
    logger.info("=" * 70)

    # Importar el módulo antes de patchear (lazy init)
    import phase1.graph as phase1_graph

    # Mockear RAG context y regime detector (no tenemos vector store aún)
    # SearXNG, Scrapling y CoinGecko son reales — los agentes los llaman via tool calling
    with patch.object(phase1_graph, "build_rag_context", side_effect=mock_build_rag_context), \
         patch.object(phase1_graph, "detect_regime", side_effect=mock_detect_regime):

        start = datetime.now(UTC)
        result = await phase1_graph.run_phase1(market)
        elapsed = (datetime.now(UTC) - start).total_seconds()

    # --- Resultados ---
    logger.info("=" * 70)
    logger.info("RESULTADOS — %.1f segundos", elapsed)
    logger.info("=" * 70)

    if result.news_summary:
        logger.info("\n--- NEWS ANALYST ---\n%s", result.news_summary)

    if result.sentiment_summary:
        logger.info("\n--- SENTIMENT ANALYST ---\n%s", result.sentiment_summary)

    if result.market_analysis:
        logger.info("\n--- MARKET ANALYST ---\n%s", result.market_analysis)

    if result.time_decay_summary:
        logger.info("\n--- TIME DECAY ANALYST ---\n%s", result.time_decay_summary)

    if result.bull_argument:
        logger.info("\n--- BULL RESEARCHER ---\n%s", result.bull_argument)

    if result.bear_argument:
        logger.info("\n--- BEAR RESEARCHER ---\n%s", result.bear_argument)

    if result.devil_critique:
        logger.info("\n--- DEVIL'S ADVOCATE ---\n%s", result.devil_critique)

    if result.signal:
        s = result.signal
        logger.info("\n" + "=" * 70)
        logger.info("SIGNAL FINAL")
        logger.info("=" * 70)
        logger.info("Action:      %s", s.action)
        logger.info("Confidence:  %.2f", s.confidence)
        logger.info("Est. Prob:   %.2f", s.estimated_probability)
        logger.info("Market Prob: %.2f", s.market_probability)
        logger.info("Edge:        %.3f", s.edge)
        logger.info("Regime:      %s", s.regime)
        logger.info("Urgency:     %.3f", s.temporal_urgency)
        logger.info("Reasoning:   %s", s.reasoning)
        if s.alerts:
            logger.info("Alerts:      %s", s.alerts)
    else:
        logger.warning("NO SE GENERO SIGNAL")
        if result.errors:
            for err in result.errors:
                logger.error("Error: %s", err)

    if result.errors:
        logger.warning("Errores durante ejecucion: %s", result.errors)


if __name__ == "__main__":
    asyncio.run(main())
