"""Diagnóstico de token IDs — compara market.id vs clobTokenIds vs CLOB real."""
from __future__ import annotations

import asyncio
import sys
import os
import logging

logging.basicConfig(level=logging.WARNING)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from infrastructure.market.gamma import fetch_active_markets
from infrastructure.market.polymarket import get_order_book


async def try_book(token_id: str) -> tuple[float | None, str | None]:
    try:
        book = await get_order_book(token_id)
        return book.spread, None
    except Exception as e:
        return None, str(e)[:60]


async def main():
    print("Fetching top 5 markets by volume from Gamma...")
    markets = await fetch_active_markets()
    markets.sort(key=lambda m: float(m.get("volume24hr") or 0), reverse=True)

    for i, m in enumerate(markets[:5]):
        q = (m.get("question") or m.get("groupItemTitle", ""))[:55]
        mid = m.get("id", "")
        raw_clob = m.get("clobTokenIds")
        vol = m.get("volume24hr")
        gamma_spread = m.get("spread")
        best_bid = m.get("bestBid")
        best_ask = m.get("bestAsk")

        # Parsear clobTokenIds
        if isinstance(raw_clob, str):
            import json
            try:
                clob_ids = json.loads(raw_clob)
            except Exception:
                clob_ids = []
        elif isinstance(raw_clob, list):
            clob_ids = raw_clob
        else:
            clob_ids = []

        print(f"\n{'='*65}")
        print(f"[{i+1}] {q}")
        print(f"  volume24hr : {vol}")
        print(f"  Gamma spread: {gamma_spread}  bestBid={best_bid}  bestAsk={best_ask}")
        print(f"  market.id  : {mid}")
        print(f"  clobTokenIds: {clob_ids}")

        # Probar cada token_id en el CLOB
        ids_to_try = []
        if clob_ids:
            for idx, tid in enumerate(clob_ids[:2]):
                ids_to_try.append((f"clobTokenIds[{idx}]", str(tid)))
        ids_to_try.append(("market.id", mid))

        for label, tid in ids_to_try:
            spread, err = await try_book(tid)
            if err:
                print(f"  CLOB {label}: ERROR — {err}")
            else:
                print(f"  CLOB {label}: spread={spread:.4f}")


if __name__ == "__main__":
    asyncio.run(main())
