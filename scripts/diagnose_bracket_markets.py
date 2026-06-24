"""Diagnóstico de mercados bracket usando el flujo real de producción.

Reutiliza fetch_clob_markets() exactamente como lo hace el scanner en producción.
Objetivo: ver qué questions tienen patrón bracket para diseñar el filtro duro.
"""
from __future__ import annotations

import sys, os, re, asyncio
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import logging
logging.basicConfig(level=logging.INFO, format="%(asctime)s | %(name)-30s | %(message)s")

from infrastructure.market.clob_scanner import fetch_clob_markets

BRACKET_RE = re.compile(
    r'\bbetween\b'                               # "between X and Y"
    r'|\bmore than\b.+\bpoint'                   # "more than X points" (deportes)
    r'|\bless than\b.+\bpoint'
    r'|\b\d+(\.\d+)?\s*%\s*(and|to|–|-)\s*\d',  # "2.8% and 3.0%"
    re.IGNORECASE,
)


async def main():
    print("=" * 60)
    print("Obteniendo 1 página con fetch_clob_markets() (flujo real)...")
    print("=" * 60)

    entries, next_cursor = await fetch_clob_markets("MA==")
    print(f"\nEntries devueltas: {len(entries)} | next_cursor: {next_cursor}\n")

    brackets = [e for e in entries if BRACKET_RE.search(e.question or "")]
    normal   = [e for e in entries if not BRACKET_RE.search(e.question or "")]

    print(f"Normal: {len(normal)} | Bracket: {len(brackets)}")

    print("\n--- Muestra 5 normales (no deben matchear) ---")
    for e in normal[:5]:
        print(f"  OK: {e.question[:70]}")

    print(f"\n--- Brackets encontrados ({len(brackets)}) ---")
    for e in brackets:
        print(f"\n  question : {e.question}")
        print(f"  tags     : {e.tags}")
        print(f"  yes_price: {e.yes_price:.3f}")
        print(f"  spread   : {e.spread:.3f}")

    pct = len(brackets) / len(entries) * 100 if entries else 0
    print(f"\n{'='*60}")
    print(f"Tasa bracket: {len(brackets)}/{len(entries)} = {pct:.1f}%")
    print(f"Proyección ~4600 mercados: ~{int(4600 * pct / 100)} brackets")


if __name__ == "__main__":
    asyncio.run(main())
