"""Diagnóstico de liquidez CLOB vs Gamma API.

Toma los top N mercados de Gamma (por volumen), consulta el CLOB real
en paralelo y muestra la comparación spread Gamma vs spread CLOB.

Uso:
    python scripts/diagnose_clob_liquidity.py          # top 50
    python scripts/diagnose_clob_liquidity.py --top 100
    python scripts/diagnose_clob_liquidity.py --top 50 --max-spread 0.20
"""
from __future__ import annotations

import asyncio
import argparse
import sys
import os
import logging

# Silenciar logs del pipeline durante diagnóstico
logging.basicConfig(level=logging.WARNING)

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from datetime import datetime, UTC
from infrastructure.market.gamma import fetch_active_markets, parse_clob_token_id, parse_spread, parse_yes_price, parse_resolution_date, parse_tags
from infrastructure.market.polymarket import get_order_book


async def check_clob(market_id: str, gamma_spread: float, question: str) -> dict:
    """Consulta el CLOB real para un market_id."""
    try:
        book = await get_order_book(market_id)
        return {
            "market_id": market_id,
            "question": question,
            "gamma_spread": gamma_spread,
            "clob_spread": book.spread,
            "best_bid": book.best_bid,
            "best_ask": book.best_ask,
            "bid_depth": book.bid_depth_usdc,
            "ask_depth": book.ask_depth_usdc,
            "total_liquidity": book.total_liquidity_usdc,
            "error": None,
        }
    except Exception as e:
        return {
            "market_id": market_id,
            "question": question,
            "gamma_spread": gamma_spread,
            "clob_spread": None,
            "best_bid": None,
            "best_ask": None,
            "bid_depth": 0.0,
            "ask_depth": 0.0,
            "total_liquidity": 0.0,
            "error": str(e),
        }


async def main(top_n: int, max_spread_filter: float) -> None:
    print(f"\n{'='*70}")
    print(f"  DIAGNÓSTICO CLOB LIQUIDITY — top {top_n} mercados Gamma")
    print(f"  Hora UTC: {datetime.now(UTC).strftime('%Y-%m-%d %H:%M:%S')}")
    print(f"{'='*70}\n")

    print("Fetching markets from Gamma API...")
    raw_markets = await fetch_active_markets()
    print(f"Total mercados Gamma: {len(raw_markets)}")

    # Ordenar por volume24hr descendente, tomar top N
    def vol(m):
        try:
            return float(m.get("volume24hr") or 0)
        except Exception:
            return 0.0

    def liq(m):
        try:
            return float(m.get("liquidityNum") or m.get("liquidity") or 0)
        except Exception:
            return 0.0

    raw_markets.sort(key=vol, reverse=True)
    top_markets = raw_markets[:top_n]

    print(f"Consultando CLOB para {len(top_markets)} mercados en paralelo...\n")

    # Preparar tasks en paralelo (con semáforo para no saturar)
    sem = asyncio.Semaphore(10)

    async def check_with_sem(m):
        async with sem:
            mid = parse_clob_token_id(m)
            gamma_sp = parse_spread(m)
            question = m.get("question") or m.get("groupItemTitle", "")[:60]
            return await check_clob(mid, gamma_sp, question)

    results = await asyncio.gather(*[check_with_sem(m) for m in top_markets])

    # Clasificar resultados
    liquid = [r for r in results if r["clob_spread"] is not None and r["clob_spread"] <= max_spread_filter]
    illiquid = [r for r in results if r["clob_spread"] is not None and r["clob_spread"] > max_spread_filter]
    errors = [r for r in results if r["error"] is not None]

    # Ordenar líquidos por spread ascendente
    liquid.sort(key=lambda r: r["clob_spread"])

    print(f"{'='*70}")
    print(f"  MERCADOS LÍQUIDOS (CLOB spread ≤ {max_spread_filter}) — {len(liquid)}/{len(top_markets)}")
    print(f"{'='*70}")
    if liquid:
        print(f"  {'Spread':>8}  {'Bid':>6}  {'Ask':>6}  {'Liq USDC':>10}  {'Gamma Sp':>8}  Pregunta")
        print(f"  {'-'*8}  {'-'*6}  {'-'*6}  {'-'*10}  {'-'*8}  {'-'*40}")
        for r in liquid:
            print(
                f"  {r['clob_spread']:>8.4f}  {r['best_bid']:>6.3f}  {r['best_ask']:>6.3f}"
                f"  {r['total_liquidity']:>10.0f}  {r['gamma_spread']:>8.4f}  {r['question'][:50]}"
            )
    else:
        print("  *** NINGÚN mercado tiene liquidez ahora mismo ***")

    print(f"\n{'='*70}")
    print(f"  DISTRIBUCIÓN DE SPREADS CLOB")
    print(f"{'='*70}")
    brackets = [
        ("≤ 0.05", 0.05),
        ("≤ 0.10", 0.10),
        ("≤ 0.15", 0.15),
        ("≤ 0.20", 0.20),
        ("≤ 0.30", 0.30),
        ("≤ 0.50", 0.50),
        ("> 0.50", float("inf")),
    ]
    valid = [r for r in results if r["clob_spread"] is not None]
    prev = 0.0
    for label, upper in brackets:
        if upper == float("inf"):
            count = sum(1 for r in valid if r["clob_spread"] > 0.50)
        else:
            count = sum(1 for r in valid if prev < r["clob_spread"] <= upper)
        bar = "█" * count
        print(f"  {label:>8}  {bar:<30} {count}")
        prev = upper

    print(f"\n{'='*70}")
    print(f"  RESUMEN")

    print(f"{'='*70}")
    print(f"  Mercados consultados : {len(top_markets)}")
    print(f"  Con liquidez (≤{max_spread_filter}) : {len(liquid)}")
    print(f"  Sin liquidez (>{max_spread_filter}) : {len(illiquid)}")
    print(f"  Errores CLOB         : {len(errors)}")
    if valid:
        avg_spread = sum(r["clob_spread"] for r in valid) / len(valid)
        min_spread = min(r["clob_spread"] for r in valid)
        print(f"  Spread CLOB promedio : {avg_spread:.4f}")
        print(f"  Spread CLOB mínimo   : {min_spread:.4f}")

    if errors:
        print(f"\n  ERRORES:")
        for e in errors[:5]:
            print(f"    {e['question'][:50]} → {e['error'][:80]}")

    print()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Diagnóstico de liquidez CLOB vs Gamma")
    parser.add_argument("--top", type=int, default=50, help="Top N mercados por volumen (default: 50)")
    parser.add_argument("--max-spread", type=float, default=0.15, help="Umbral para considerar 'líquido' (default: 0.15)")
    args = parser.parse_args()

    asyncio.run(main(args.top, args.max_spread))
