"""Test de integración Fase 0 → Fase 1 → Fase 2.

Ejecuta el ciclo completo:
    1. Fase 0 escanea Polymarket vía CLOB sampling markets (spread real)
    2. Procesa los top N candidatos secuencialmente
    3. Fase 1 analiza cada uno con LLMs reales (debate multi-agente)
    4. Muestra resumen comparativo al final — destaca mercados accionables
    5. Fase 2: para cada señal accionable → sizing Kelly + validación + mock trade

Las órdenes NO se envían al mercado — place_limit_order está mockeado.
Todo lo demás es real: scanner CLOB, analistas LLM, sizing Kelly, validación pre-trade.

Uso:
    conda activate tradingagent
    cd proyecto
    python scripts/run_phase0_phase1_phase2_test.py           # top 15
    python scripts/run_phase0_phase1_phase2_test.py --top 5   # solo top 5
    python scripts/run_phase0_phase1_phase2_test.py --filter "Lakers"  # uno específico

Requisitos:
    - .env configurado con GEMINI_API_KEY
    - SearXNG corriendo en Docker
    - Acceso a internet (Polymarket CLOB + CoinGecko)
    - place_limit_order: mockeado — no requiere POLYMARKET_API_KEY
"""
from __future__ import annotations

import argparse
import asyncio
import logging
import sys
import os
import time
from datetime import datetime, UTC, timedelta
from unittest.mock import AsyncMock, patch

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(name)-30s | %(levelname)-5s | %(message)s",
    datefmt="%H:%M:%S",
)
logging.getLogger("litellm").setLevel(logging.WARNING)
logging.getLogger("httpx").setLevel(logging.INFO)

logger = logging.getLogger("run_phase0_phase1_phase2")

from config.settings import settings
from core.models.market import Market
from core.models.signal import Signal
from core.models.regime import RegimeState, RegimeMultipliers
from core.exceptions import PreTradeValidationError
from phase0.scanner import run_scan
from phase0.queue import pop_next, mark_done, mark_failed, init_queue
from phase0.models import MarketCandidate
from orchestrator.pipeline import _build_market_from_candidate
from phase2.sizing import compute_sizing
from phase2.validator import validate
from infrastructure.db.sqlite import init_db


def _candidate_to_market(candidate: MarketCandidate) -> Market:
    return _build_market_from_candidate(candidate)


async def _run_phase1_for(candidate: MarketCandidate, idx: int, total: int) -> tuple[float, Signal | None, str | None]:
    """Ejecuta Fase 1 para un candidato. Retorna (elapsed, signal, system_facts)."""
    from phase1.graph import run_phase1

    market = _candidate_to_market(candidate)
    multipliers = RegimeMultipliers()

    t1 = time.monotonic()
    try:
        with patch("phase1.graph.build_rag_context", new_callable=AsyncMock, return_value=([], [])):
            final_state = await run_phase1(market, multipliers)
    except Exception as e:
        logger.error("Phase 1 failed for %s: %s", candidate.question[:50], e, exc_info=True)
        mark_failed(candidate.market_id)
        return time.monotonic() - t1, None, None

    elapsed = time.monotonic() - t1
    mark_done(candidate.market_id)

    # --- Razonamiento interno ---
    print(f"\n{'=' * 70}")
    print(f"RAZONAMIENTO [{idx}/{total}] — {candidate.question[:60]}")
    print(f"{'=' * 70}")

    if final_state.system_facts:
        print(f"\n[SYSTEM FACTS]\n{final_state.system_facts}")
    else:
        print("\n[SYSTEM FACTS] — ninguno")

    if final_state.news_summary:
        print(f"\n[NEWS]\n{final_state.news_summary}")
    if final_state.sentiment_summary:
        print(f"\n[SENTIMENT]\n{final_state.sentiment_summary}")
    if final_state.market_analysis:
        print(f"\n[MARKET]\n{final_state.market_analysis}")
    if final_state.bull_argument:
        print(f"\n[BULL]\n{final_state.bull_argument}")
    if final_state.bear_argument:
        print(f"\n[BEAR]\n{final_state.bear_argument}")
    if final_state.devil_critique:
        print(f"\n[DEVIL'S ADVOCATE]\n{final_state.devil_critique}")

    signal = final_state.signal
    if signal:
        print(f"\n  → {signal.action} | conf={signal.confidence:.2f} | est={signal.estimated_probability:.2f} | edge={signal.edge:.3f} | {elapsed:.1f}s")

    return elapsed, signal, final_state.system_facts


def _run_phase2_for(candidate: MarketCandidate, signal: Signal) -> None:
    """Ejecuta Fase 2 (sizing + validación + mock trade) para una señal accionable."""
    print(f"\n{'~' * 70}")
    print(f"FASE 2 — {candidate.question[:60]}")
    print(f"{'~' * 70}")
    print(f"  Action: {signal.action} | edge={signal.edge:.3f} | conf={signal.confidence:.2f}")

    market = _candidate_to_market(candidate)
    multipliers = RegimeMultipliers()
    regime = RegimeState(
        regime=signal.regime,
        multiplier=multipliers.get(signal.regime),
    )

    # --- Sizing Kelly ---
    sizing = compute_sizing(
        signal=signal,
        regime=regime,
        portfolio_usdc=settings.portfolio_usdc,
        fee_rate=settings.polymarket_fee_rate,
    )

    if sizing.abort:
        print(f"  → ABORT en sizing: {sizing.abort_reason}")
        return

    print(f"\n  Sizing Kelly:")
    print(f"    kelly_f_raw:      {sizing.kelly_f_raw:.4f}")
    print(f"    kelly_f_adj:      {sizing.kelly_f_adjusted:.4f}")
    print(f"    sizing_usdc:      {sizing.sizing_usdc:.2f} USDC")
    print(f"    estimated_fees:   {sizing.estimated_fees:.2f} USDC")
    print(f"    estimated_profit: {sizing.estimated_profit:.2f} USDC")
    fee_ratio = (sizing.estimated_fees / sizing.estimated_profit * 100) if sizing.estimated_profit else 0
    print(f"    fee_ratio:        {fee_ratio:.1f}%")

    # --- Validación pre-trade ---
    try:
        validate(
            signal=signal,
            market=market,
            portfolio_usdc=settings.portfolio_usdc,
            current_exposure_usdc=0.0,
            proposed_sizing_usdc=sizing.sizing_usdc,
            estimated_fees=sizing.estimated_fees,
            estimated_profit=sizing.estimated_profit,
        )
        print(f"\n  Validación: ✓ PASS — todas las condiciones OK")
    except PreTradeValidationError as e:
        print(f"\n  Validación: ✗ ABORT — {e}")
        return

    # --- Ejecución (mockeada) ---
    print(f"\n  Ejecución (mock):")
    print(f"    order_id:  mock-order-dryrun-001")
    print(f"    status:    MATCHED")
    print(f"    price:     {signal.market_probability:.4f}")
    print(f"    size:      {sizing.sizing_usdc:.2f} USDC")
    print(f"  → TRADE EJECUTADO (mock)")


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--filter", default=None, help="Procesar solo el candidato que contenga este substring")
    parser.add_argument("--top", type=int, default=15, help="Top N candidatos a procesar (default: 15)")
    args = parser.parse_args()

    init_db()

    print("=" * 70)
    print("INTEGRATION TEST — Phase 0 → Phase 1 → Phase 2 (mock execution)")
    print("=" * 70)
    print(f"Portfolio:  {settings.portfolio_usdc:.2f} USDC")
    print(f"Fee rate:   {settings.polymarket_fee_rate * 100:.1f}%")

    # --- FASE 0: Scan ---
    print("\n[FASE 0] Escaneando mercados reales de Polymarket...")
    t0 = time.monotonic()
    candidates = await run_scan()
    scan_elapsed = time.monotonic() - t0

    if not candidates:
        print("\n⚠ Sin candidatos — ajusta filtros en constants.py")
        return

    print(f"\n✓ {len(candidates)} candidatos en {scan_elapsed:.1f}s\n")
    for i, c in enumerate(candidates, 1):
        print(f"  {i:>2}. [{c.yes_price:.2f}] spread={c.spread:.4f} | {c.question[:60]}")
        print(f"      Days={c.days_to_resolution:.1f} | Tags={c.tags}")

    # --- Seleccionar candidatos ---
    if args.filter:
        to_process = [c for c in candidates if args.filter.lower() in c.question.lower()]
        if not to_process:
            print(f"\n⚠ No se encontró candidato con '{args.filter}'.")
            return
    else:
        to_process = candidates[:args.top]

    print(f"\n→ Procesando {len(to_process)} candidato(s) secuencialmente...\n")

    # --- FASE 1 ---
    results: list[tuple[MarketCandidate, float, Signal | None, str | None]] = []
    test_start = time.monotonic()

    for i, candidate in enumerate(to_process, 1):
        print(f"\n{'#' * 70}")
        print(f"# [{i}/{len(to_process)}] {candidate.question[:60]}")
        print(f"#   YES={candidate.yes_price:.2f} | Days={candidate.days_to_resolution:.1f} | Tags={candidate.tags}")
        print(f"{'#' * 70}")

        elapsed, signal, system_facts = await _run_phase1_for(candidate, i, len(to_process))
        results.append((candidate, elapsed, signal, system_facts))

        # Anunciar si encontramos edge
        if signal and signal.action != "WAIT" and signal.edge > 0.05:
            print(f"\n*** EDGE ENCONTRADO: {signal.action} | edge={signal.edge:.3f} | conf={signal.confidence:.2f} ***")

    # --- RESUMEN COMPARATIVO ---
    total_elapsed = time.monotonic() - test_start
    print(f"\n{'=' * 70}")
    print(f"RESUMEN COMPARATIVO — {len(results)} mercados | {total_elapsed:.1f}s")
    print(f"{'=' * 70}")
    print(f"  {'#':<4} {'Action':<8} {'Conf':<6} {'Est%':<6} {'Mkt%':<6} {'Edge':<7} {'Spread':<7} {'Days':<5} {'Question'}")
    print(f"  {'-'*4} {'-'*8} {'-'*6} {'-'*6} {'-'*6} {'-'*7} {'-'*7} {'-'*5} {'-'*40}")

    for i, (candidate, elapsed, signal, _) in enumerate(results, 1):
        if signal:
            marker = " <<<" if signal.action != "WAIT" and signal.edge > 0.05 else ""
            print(
                f"  {i:<4} {signal.action:<8} {signal.confidence:<6.2f} "
                f"{signal.estimated_probability:<6.2f} {signal.market_probability:<6.2f} "
                f"{signal.edge:<7.3f} {candidate.spread:<7.4f} {candidate.days_to_resolution:<5.1f} "
                f"{candidate.question[:40]}{marker}"
            )
        else:
            print(f"  {i:<4} {'ERROR':<8} {'—':<6} {'—':<6} {'—':<6} {'—':<7} {candidate.spread:<7.4f} {candidate.days_to_resolution:<5.1f} {candidate.question[:40]}")

    actionable = [(c, s) for c, _, s, _ in results if s and s.action != "WAIT" and s.edge > 0.05]
    if actionable:
        print(f"\n*** MERCADOS ACCIONABLES ({len(actionable)}) ***")
        for c, s in actionable:
            print(f"   {s.action} | edge={s.edge:.3f} | conf={s.confidence:.2f} | {c.question[:60]}")
    else:
        print("\n  Sin mercados accionables en este ciclo.")

    # --- FASE 2: Sizing + Validación + Mock Trade ---
    print(f"\n{'=' * 70}")
    print(f"FASE 2 — Sizing + Validación + Ejecución (mock)")
    print(f"{'=' * 70}")

    if not actionable:
        print("  Sin señales accionables para procesar en Fase 2.")
    else:
        for candidate, signal in actionable:
            _run_phase2_for(candidate, signal)

    print(f"\n{'=' * 70}")
    print(f"TEST COMPLETADO — {time.monotonic() - test_start + scan_elapsed:.1f}s total")
    print(f"{'=' * 70}")


if __name__ == "__main__":
    asyncio.run(main())
