"""Diagnóstico de filtros duros — muestra por qué los candidatos son rechazados."""
from __future__ import annotations

import asyncio, sys, os, logging
logging.basicConfig(level=logging.WARNING)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from datetime import datetime, UTC
from infrastructure.market.clob_scanner import fetch_clob_markets
from config.constants import (
    SCANNER_MIN_VOLUME_24H, SCANNER_MIN_LIQUIDITY, SCANNER_MAX_SPREAD,
    SCANNER_MIN_DAYS, SCANNER_MAX_DAYS,
    SCANNER_VOLATILITY_PRICE_LOW, SCANNER_VOLATILITY_PRICE_HIGH,
    SCANNER_THETA_PRICE_LOW_MIN, SCANNER_THETA_PRICE_LOW_MAX,
    SCANNER_THETA_PRICE_HIGH_MIN, SCANNER_THETA_PRICE_HIGH_MAX,
)


async def main():
    print("Fetching CLOB markets...")
    entries = await fetch_clob_markets()
    print(f"Total entries: {len(entries)}\n")

    rejected = {"no_question": 0, "no_days": 0, "volume": 0, "liquidity": 0, "spread": 0, "days": 0, "price_mode": 0}
    passed = []

    for e in entries:
        if not e.question:
            rejected["no_question"] += 1
            continue

        days = None
        if e.resolution_date:
            delta = e.resolution_date - datetime.now(UTC)
            days = max(0.0, delta.total_seconds() / 86400)

        if days is None:
            rejected["no_days"] += 1
            continue
        if e.volume_24h < SCANNER_MIN_VOLUME_24H:
            rejected["volume"] += 1
            continue
        if e.liquidity < SCANNER_MIN_LIQUIDITY:
            rejected["liquidity"] += 1
            continue
        if e.spread > SCANNER_MAX_SPREAD:
            rejected["spread"] += 1
            continue
        if not (SCANNER_MIN_DAYS <= days <= SCANNER_MAX_DAYS):
            rejected["days"] += 1
            continue

        # Check si califica para algún modo
        p = e.yes_price
        vol_ok = SCANNER_VOLATILITY_PRICE_LOW <= p <= SCANNER_VOLATILITY_PRICE_HIGH
        theta_ok = (SCANNER_THETA_PRICE_LOW_MIN <= p <= SCANNER_THETA_PRICE_LOW_MAX or
                    SCANNER_THETA_PRICE_HIGH_MIN <= p <= SCANNER_THETA_PRICE_HIGH_MAX)
        if not vol_ok and not theta_ok:
            rejected["price_mode"] += 1
            continue

        passed.append(e)

    print("=== Rechazo por filtro ===")
    total = len(entries)
    for k, v in rejected.items():
        print(f"  {k:<15}: {v:>4}  ({v/total*100:.1f}%)")
    print(f"  {'PASSED':<15}: {len(passed):>4}")

    # Distribución de campos clave para entender los rechazos
    print("\n=== Distribución volume_24h (todos) ===")
    buckets = [0, 100, 500, 1000, 5000, 10000, float("inf")]
    labels =  ["0", "1-100", "101-500", "501-1k", "1k-5k", "5k-10k", ">10k"]
    for i, label in enumerate(labels):
        lo = buckets[i]
        hi = buckets[i+1]
        count = sum(1 for e in entries if lo <= e.volume_24h < hi)
        print(f"  {label:<10}: {'█'*count} {count}")

    print("\n=== Distribución liquidity (todos) ===")
    liq_buckets = [0, 100, 1000, 5000, 10000, float("inf")]
    liq_labels  = ["0", "1-100", "101-1k", "1k-5k", "5k-10k", ">10k"]
    for i, label in enumerate(liq_labels):
        lo = liq_buckets[i]
        hi = liq_buckets[i+1]
        count = sum(1 for e in entries if lo <= e.liquidity < hi)
        print(f"  {label:<10}: {'█'*min(count,50)} {count}")

    print("\n=== Distribución days_to_resolution (con question y spread≤0.05) ===")
    liquid_with_q = [e for e in entries if e.question and e.spread <= SCANNER_MAX_SPREAD]
    print(f"  Con question y spread≤{SCANNER_MAX_SPREAD}: {len(liquid_with_q)}")
    for e in liquid_with_q[:10]:
        days = None
        if e.resolution_date:
            delta = e.resolution_date - datetime.now(UTC)
            days = max(0.0, delta.total_seconds() / 86400)
        print(f"  spread={e.spread:.4f} vol={e.volume_24h:.0f} liq={e.liquidity:.0f} days={days} | {e.question[:50]}")

    if passed:
        print(f"\n=== {len(passed)} candidatos que PASAN todos los filtros ===")
        for e in passed[:10]:
            days = (e.resolution_date - datetime.now(UTC)).total_seconds() / 86400
            print(f"  spread={e.spread:.4f} vol={e.volume_24h:.0f} liq={e.liquidity:.0f} days={days:.1f} p={e.yes_price:.3f} | {e.question[:55]}")


if __name__ == "__main__":
    asyncio.run(main())
