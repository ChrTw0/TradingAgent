"""Script de prueba para Fase 2 — Sizing, Validación y Ejecución.

Toma una señal simulada (como si viniera de Fase 1) y ejecuta el pipeline
completo de Fase 2: sizing Kelly → pre-trade validation → (mock) execute.

La orden real NO se envía al mercado — place_limit_order está mockeado.
Muestra el resultado de cada etapa para verificar que el flujo es correcto.

Uso:
    conda activate tradingagent
    cd proyecto
    python scripts/run_phase2_test.py
"""
from __future__ import annotations

import asyncio
import logging
import os
import sys
from datetime import datetime, UTC, timedelta
from unittest.mock import AsyncMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from core.models.market import Market
from core.models.regime import RegimeState, RegimeMultipliers
from core.models.signal import Signal
from core.exceptions import PreTradeValidationError
from phase2.sizing import compute_sizing
from phase2.validator import validate

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(name)-25s | %(levelname)-5s | %(message)s",
    datefmt="%H:%M:%S",
)
logging.getLogger("httpx").setLevel(logging.WARNING)

logger = logging.getLogger("run_phase2")

# ---------------------------------------------------------------------------
# Escenarios de prueba
# ---------------------------------------------------------------------------

SCENARIOS = [
    {
        "name": "YES con edge alto — debería ejecutar",
        "action": "YES",
        "estimated_probability": 0.75,
        "market_probability": 0.55,
        "confidence": 0.85,
        "temporal_urgency": 0.80,
        "spread": 0.03,
        "regime": "BULL",
    },
    {
        "name": "NO con edge medio — debería ejecutar",
        "action": "NO",
        "estimated_probability": 0.30,
        "market_probability": 0.50,
        "confidence": 0.70,
        "temporal_urgency": 0.60,
        "spread": 0.04,
        "regime": "LATERAL",
    },
    {
        "name": "YES en régimen BEAR — sizing reducido",
        "action": "YES",
        "estimated_probability": 0.70,
        "market_probability": 0.50,
        "confidence": 0.75,
        "temporal_urgency": 0.70,
        "spread": 0.02,
        "regime": "BEAR",
    },
    {
        "name": "Edge insuficiente — debe abortar en validator",
        "action": "YES",
        "estimated_probability": 0.53,
        "market_probability": 0.50,
        "confidence": 0.65,
        "temporal_urgency": 0.70,
        "spread": 0.02,
        "regime": "BULL",
    },
    {
        "name": "Spread alto — debe abortar en validator",
        "action": "YES",
        "estimated_probability": 0.70,
        "market_probability": 0.50,
        "confidence": 0.75,
        "temporal_urgency": 0.70,
        "spread": 0.20,
        "regime": "BULL",
    },
    {
        "name": "WAIT — debe encolarse en watching queue",
        "action": "WAIT",
        "estimated_probability": 0.55,
        "market_probability": 0.50,
        "confidence": 0.58,
        "temporal_urgency": 0.40,
        "spread": 0.03,
        "regime": "LATERAL",
    },
]


def _make_signal(scenario: dict) -> Signal:
    return Signal(
        market_id="test-israel-lebanon-ceasefire",
        action=scenario["action"],
        confidence=scenario["confidence"],
        estimated_probability=scenario["estimated_probability"],
        market_probability=scenario["market_probability"],
        regime=scenario["regime"],
        temporal_urgency=scenario["temporal_urgency"],
        reasoning=f"Test scenario: {scenario['name']}",
    )


def _make_market(scenario: dict) -> Market:
    return Market(
        market_id="test-israel-lebanon-ceasefire",
        question="Will Israel and Lebanon sign a ceasefire agreement by April 2026?",
        category="Geopolitics",
        resolution_date=datetime.now(UTC) + timedelta(days=12),
        current_price_yes=scenario["market_probability"],
        volume_24h_usdc=0.0,
        volume_7d_usdc=0.0,
        spread=scenario["spread"],
    )


async def run_scenario(scenario: dict, portfolio_usdc: float) -> None:
    name = scenario["name"]
    sep = "-" * 65

    logger.info("\n%s", sep)
    logger.info("ESCENARIO: %s", name)
    logger.info("%s", sep)

    signal = _make_signal(scenario)
    market = _make_market(scenario)
    multipliers = RegimeMultipliers()
    regime = RegimeState(
        regime=signal.regime,
        multiplier=multipliers.get(signal.regime),
    )

    logger.info("Action:      %s", signal.action)
    logger.info("Edge:        %.3f", signal.edge)
    logger.info("Confidence:  %.2f", signal.confidence)
    logger.info("Spread:      %.3f", market.spread)
    logger.info("Regime:      %s (multiplier=%.2f)", regime.regime, regime.multiplier)
    logger.info("Urgency:     %.2f", signal.temporal_urgency)

    # --- WAIT: solo mostrar que se encolaría ---
    if signal.action == "WAIT":
        logger.info("→ WAIT — se encolaría en watching queue (price=%.3f)", market.current_price_yes)
        return

    # --- Sizing ---
    sizing = compute_sizing(signal, regime, portfolio_usdc=portfolio_usdc, fee_rate=0.02)

    if sizing.abort:
        logger.warning("→ ABORT en sizing: %s", sizing.abort_reason)
        return

    logger.info("\nSizing Kelly:")
    logger.info("  kelly_f_raw:     %.4f", sizing.kelly_f_raw)
    logger.info("  kelly_f_adj:     %.4f", sizing.kelly_f_adjusted)
    logger.info("  sizing_usdc:     %.2f USDC", sizing.sizing_usdc)
    logger.info("  estimated_fees:  %.2f USDC", sizing.estimated_fees)
    logger.info("  estimated_profit: %.2f USDC", sizing.estimated_profit)
    logger.info("  fee_ratio:       %.1f%%", (sizing.estimated_fees / sizing.estimated_profit * 100) if sizing.estimated_profit else 0)

    # --- Validación ---
    try:
        validate(
            signal=signal,
            market=market,
            portfolio_usdc=portfolio_usdc,
            current_exposure_usdc=0.0,
            proposed_sizing_usdc=sizing.sizing_usdc,
            estimated_fees=sizing.estimated_fees,
            estimated_profit=sizing.estimated_profit,
        )
        logger.info("\nValidación: ✓ PASS — todas las condiciones OK")
    except PreTradeValidationError as e:
        logger.warning("\nValidación: ✗ ABORT — %s", e)
        return

    # --- Ejecución (mockeada) ---
    mock_result = {
        "order_id": "mock-order-abc123",
        "status": "MATCHED",
        "price": signal.market_probability,
        "size": sizing.sizing_usdc,
    }

    logger.info("\nEjecución (mock):")
    logger.info("  order_id:  %s", mock_result["order_id"])
    logger.info("  status:    %s", mock_result["status"])
    logger.info("  price:     %.4f", mock_result["price"])
    logger.info("  size:      %.2f USDC", mock_result["size"])
    logger.info("→ TRADE EJECUTADO")


async def main() -> None:
    portfolio_usdc = 500.0

    logger.info("=" * 65)
    logger.info("PHASE 2 TEST — Sizing + Validación + Ejecución (mock)")
    logger.info("=" * 65)
    logger.info("Portfolio: %.2f USDC", portfolio_usdc)

    for scenario in SCENARIOS:
        await run_scenario(scenario, portfolio_usdc)

    logger.info("\n%s", "=" * 65)
    logger.info("TEST COMPLETADO")
    logger.info("=" * 65)


if __name__ == "__main__":
    asyncio.run(main())
