"""Test de integración Fase 0 → Fase 1.

Ejecuta el ciclo completo:
    1. Fase 0 escanea Polymarket vía CLOB sampling markets (spread real)
    2. Procesa los top N candidatos secuencialmente
    3. Fase 1 analiza cada uno con LLMs reales (debate multi-agente)
    4. Muestra resumen comparativo al final — destaca mercados accionables

Uso:
    conda activate tradingagent
    cd proyecto
    python scripts/run_phase0_phase1_test.py              # top 15
    python scripts/run_phase0_phase1_test.py --top 5      # solo top 5
    python scripts/run_phase0_phase1_test.py --filter "Lakers"  # uno específico

Requisitos:
    - .env configurado con GEMINI_API_KEY
    - SearXNG corriendo en Docker
    - Acceso a internet (Polymarket CLOB + CoinGecko)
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

logger = logging.getLogger("run_phase0_phase1")

from core.models.market import Market
from core.models.signal import Signal
from core.models.regime import RegimeState, RegimeMultipliers
from phase0.scanner import run_scan
from phase0.queue import pop_next, mark_done, mark_failed, init_queue
from phase0.models import MarketCandidate
from orchestrator.pipeline import _build_market_from_candidate
from phase2.position import kelly_fraction, token_price, token_prob


def _candidate_to_market(candidate: MarketCandidate) -> Market:
    return _build_market_from_candidate(candidate)


def _kelly_info(signal: Signal) -> str:
    """Muestra f* Kelly con perspectiva correcta YES/NO."""
    if signal.action == "WAIT":
        return "N/A (WAIT)"
    p_market = token_price(signal)   # precio del token comprado
    p_belief = token_prob(signal)    # prob estimada del outcome comprado
    f = kelly_fraction(p_market, p_belief)
    return f"f*={f:.3f} (token_price={p_market:.3f} token_prob={p_belief:.3f})"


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

    if final_state.errors:
        print(f"\n[ERRORS] {final_state.errors}")
    if final_state.alerts:
        print(f"\n[ALERTS] {final_state.alerts}")
    if final_state.news_summary:
        print(f"\n[NEWS]\n{final_state.news_summary}")
    else:
        print("\n[NEWS] — vacío (news_analyst falló o devolvió vacío)")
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
        print(f"\n[DECISION]")
        print(f"  Action    : {signal.action}")
        print(f"  Est. prob : {signal.estimated_probability:.3f}")
        print(f"  Market    : {signal.market_probability:.3f}")
        print(f"  Edge      : {signal.edge:.3f}")
        print(f"  Confidence: {signal.confidence:.3f}")
        print(f"  Regime    : {signal.regime}")
        print(f"  Kelly f*  : {_kelly_info(signal)}")
        print(f"  Reasoning : {signal.reasoning}")
        print(f"  Elapsed   : {elapsed:.1f}s")
    else:
        print(f"\n[DECISION] — sin signal (phase1 abortó antes del Trader)")

    return elapsed, signal, final_state.system_facts


async def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--filter", default=None, help="Procesar solo el candidato que contenga este substring")
    parser.add_argument("--top", type=int, default=15, help="Top N candidatos a procesar (default: 15)")
    parser.add_argument("--relax", action="store_true", help="Relajar filtros de días (max_days=90) para encontrar candidatos en test")
    parser.add_argument("--pages", type=int, default=1, help="Páginas CLOB a escanear hasta encontrar candidatos (default: 1)")
    args = parser.parse_args()

    print("=" * 70)
    print("INTEGRATION TEST — Phase 0 → Phase 1 (secuencial)")
    print("=" * 70)

    # --- FASE 0: Scan con paginación ---
    print("\n[FASE 0] Escaneando mercados reales de Polymarket...")
    if args.relax:
        import phase0.scanner as _scanner_mod
        import phase1.gatekeeper as _gatekeeper_mod
        _scanner_mod.SCANNER_MAX_DAYS = 90
        _scanner_mod.SCANNER_MIN_VOLUME_24H = 100
        _gatekeeper_mod.GATEKEEPER_MIN_URGENCY = 0.0  # test con mercados >30 días
        print("  [relax] SCANNER_MAX_DAYS=90 | SCANNER_MIN_VOLUME_24H=100 | GATEKEEPER_MIN_URGENCY=0.0\n")

    t0 = time.monotonic()
    candidates = []
    cursor = "MA=="
    for page in range(1, args.pages + 1):
        print(f"  Página {page}/{args.pages} (cursor={cursor})...")
        page_candidates, cursor = await run_scan(cursor)
        candidates.extend(page_candidates)
        print(f"  → {len(page_candidates)} candidatos en página {page} (total acumulado: {len(candidates)})")
        if len(candidates) >= args.top:
            print(f"  ✓ Suficientes candidatos ({len(candidates)} ≥ {args.top}), deteniendo scan.")
            break
        if cursor == "LTE=":
            print("  Catálogo completo recorrido.")
            break
    scan_elapsed = time.monotonic() - t0

    if not candidates:
        print(f"\n⚠ Sin candidatos tras {args.pages} página(s) — prueba --pages 5 o --relax")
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

    print(f"\nTotal: {total_elapsed:.1f}s")


if __name__ == "__main__":
    asyncio.run(main())
