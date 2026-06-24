"""Script de prueba del pipeline completo Fase 0 → Fase 1 → Fase 2.

Ejecuta ciclos reales con mercados del CLOB. Las órdenes NO se envían
al mercado — place_limit_order está mockeado. Todo lo demás es real:
scanner CLOB, analistas LLM, sizing Kelly, validación pre-trade.

Uso:
    conda activate tradingagent
    cd proyecto
    python scripts/run_pipeline_test.py

Requisitos:
    - .env configurado (GEMINI_API_KEY, SQLITE_PATH, SEARXNG_URL)
    - SearXNG corriendo en Docker
    - Polymarket CLOB: acceso público (lectura sin keys)
    - place_limit_order: mockeado — no requiere POLYMARKET_API_KEY
"""
from __future__ import annotations

import asyncio
import logging
import os
import sys
import time
from datetime import datetime, UTC
from unittest.mock import AsyncMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from config.settings import settings
from core.models.regime import RegimeMultipliers, RegimeState
from infrastructure.db.sqlite import init_db

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(name)-30s | %(levelname)-5s | %(message)s",
    datefmt="%H:%M:%S",
)
logging.getLogger("litellm").setLevel(logging.WARNING)
logging.getLogger("httpx").setLevel(logging.WARNING)

logger = logging.getLogger("run_pipeline")

# Cuántos candidatos procesar en este test (no correr todo el pipeline)
MAX_CANDIDATES = 3


async def mock_build_rag_context(market):
    return [], []


async def mock_detect_regime(multipliers=None, market_question=""):
    mults = multipliers or RegimeMultipliers()
    return RegimeState(regime="LATERAL", multiplier=mults.get("LATERAL"))


def mock_place_limit_order_result() -> dict:
    return {
        "order_id": "mock-order-dryrun-001",
        "status": "MATCHED",
        "price": 0.0,
        "size": 0.0,
    }


async def run_candidate(candidate, multipliers: RegimeMultipliers) -> None:
    from orchestrator.pipeline import _build_market_from_candidate, run_cycle

    market = _build_market_from_candidate(candidate)

    logger.info("─" * 65)
    logger.info("Market: %s", candidate.question[:70])
    logger.info("Price=%.3f | Spread=%.4f | Days=%.1f | Score=%.0f",
                candidate.yes_price, candidate.spread,
                candidate.days_to_resolution, candidate.score)

    import phase1.graph as phase1_graph

    with patch.object(phase1_graph, "build_rag_context", side_effect=mock_build_rag_context), \
         patch.object(phase1_graph, "detect_regime", side_effect=mock_detect_regime), \
         patch("phase2.executor.place_limit_order", new_callable=AsyncMock) as mock_order, \
         patch("phase2.executor.record_trade"), \
         patch("orchestrator.pipeline.notify_trade_executed", new_callable=AsyncMock), \
         patch("orchestrator.pipeline.notify_trade_aborted", new_callable=AsyncMock):

        mock_order.return_value = mock_place_limit_order_result()

        start = time.monotonic()
        try:
            record = await run_cycle(
                market=market,
                portfolio_usdc=settings.portfolio_usdc,
                fee_rate=settings.polymarket_fee_rate,
                multipliers=multipliers,
                current_exposure_usdc=0.0,
            )
            elapsed = time.monotonic() - start

            if record:
                t = record.trade
                logger.info("✓ TRADE (mock) | action=%s | size=%.2f USDC | kelly=%.3f | fees=%.2f | %.1fs",
                            t.action, t.sizing_usdc, t.kelly_f, t.fees_paid, elapsed)
            else:
                logger.info("→ No trade (WAIT o abort) | %.1fs", elapsed)

        except Exception as e:
            elapsed = time.monotonic() - start
            logger.error("✗ Cycle error | %.1fs | %s", elapsed, e)


async def main() -> None:
    init_db()

    logger.info("=" * 65)
    logger.info("PIPELINE TEST — Fase 0 → Fase 1 → Fase 2 (ejecución mock)")
    logger.info("=" * 65)
    logger.info("Portfolio:  %.2f USDC", settings.portfolio_usdc)
    logger.info("Fee rate:   %.1f%%", settings.polymarket_fee_rate * 100)
    logger.info("Max ciclos: %d", MAX_CANDIDATES)
    logger.info("=" * 65)

    # --- Fase 0: scanner real ---
    from phase0.scanner import run_scan
    logger.info("\n[FASE 0] Escaneando mercados CLOB...")
    scan_start = time.monotonic()
    candidates = await run_scan()
    scan_elapsed = time.monotonic() - scan_start
    logger.info("[FASE 0] %d candidatos en %.1fs", len(candidates), scan_elapsed)

    if not candidates:
        logger.warning("Sin candidatos — revisa el scanner o los filtros")
        return

    # --- Fase 1 → 2: procesar los primeros N candidatos ---
    multipliers = RegimeMultipliers()
    selected = candidates[:MAX_CANDIDATES]

    logger.info("\n[FASE 1→2] Procesando %d candidatos...", len(selected))

    total_start = time.monotonic()
    for i, candidate in enumerate(selected, 1):
        logger.info("\n[%d/%d]", i, len(selected))
        await run_candidate(candidate, multipliers)

    total_elapsed = time.monotonic() - total_start

    logger.info("\n%s", "=" * 65)
    logger.info("PIPELINE TEST COMPLETADO — %.1fs total", total_elapsed)
    logger.info("=" * 65)


if __name__ == "__main__":
    asyncio.run(main())
