"""Script de prueba para Fase 0 — Market Scanner.

Ejecuta un ciclo de scanning y muestra los candidatos seleccionados.

Uso:
    cd proyecto
    python scripts/run_phase0_test.py
"""
from __future__ import annotations

import asyncio
import logging
import sys
import os
import time

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(name)-30s | %(levelname)-5s | %(message)s",
    datefmt="%H:%M:%S",
)

from config.settings import settings
from phase0.scanner import run_scan
from phase0.queue import pending_count


async def main() -> None:
    print("=" * 70)
    print("PHASE 0 TEST — Market Scanner")
    print("=" * 70)
    print(f"Mode:    {settings.scanner_mode}")
    print("=" * 70)

    start = time.monotonic()
    candidates = await run_scan()
    elapsed = time.monotonic() - start

    print(f"\nCandidatos seleccionados ({len(candidates)}) — {elapsed:.1f}s\n")
    print(f"{'#':<3} {'Market ID':<45} {'Price':>6} {'Vol24h':>10} {'Liq':>10} {'Days':>6} {'Score':>12}")
    print("-" * 100)
    for i, c in enumerate(candidates, 1):
        print(
            f"{i:<3} {c.market_id[:44]:<45} {c.yes_price:>6.3f} "
            f"{c.volume_24h:>10,.0f} {c.liquidity:>10,.0f} "
            f"{c.days_to_resolution:>6.1f} {c.score:>12,.0f}"
        )

    print(f"\nCola SQLite: {pending_count()} pendientes")
    print("\nPreguntas de los candidatos:")
    for i, c in enumerate(candidates, 1):
        print(f"  {i}. {c.question}")


if __name__ == "__main__":
    asyncio.run(main())
