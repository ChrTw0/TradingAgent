"""Script temporal para verificar spreads reales del CLOB de Polymarket."""
import asyncio
import sqlite3
import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import httpx


async def main():
    conn = sqlite3.connect("data/tradingagent.db")
    rows = conn.execute(
        "SELECT market_id, question, spread FROM candidate_queue "
        "ORDER BY scanned_at DESC LIMIT 5"
    ).fetchall()
    conn.close()

    print(f"{'Scanner spread':<15} {'CLOB spread':<12} {'Bids':<6} {'Asks':<6} Question")
    print("-" * 80)

    async with httpx.AsyncClient(timeout=10.0) as client:
        for market_id, question, scanner_spread in rows:
            try:
                resp = await client.get(
                    "https://clob.polymarket.com/book",
                    params={"token_id": market_id},
                )
                data = resp.json()
                bids = data.get("bids", [])
                asks = data.get("asks", [])
                best_bid = float(bids[0]["price"]) if bids else 0.0
                best_ask = float(asks[0]["price"]) if asks else 1.0
                clob_spread = best_ask - best_bid
                print(
                    f"{scanner_spread:<15.3f} {clob_spread:<12.3f} {len(bids):<6} {len(asks):<6} "
                    f"{question[:40]}"
                )
            except Exception as e:
                print(f"{scanner_spread:<15.3f} {'ERROR':<12} {'?':<6} {'?':<6} {question[:40]} | {e}")


if __name__ == "__main__":
    asyncio.run(main())
