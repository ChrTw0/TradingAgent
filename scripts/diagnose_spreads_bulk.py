"""Verifica spreads reales via get_prices (bulk BUY+SELL) en sampling markets.

get_prices con BookParams es el mÃ©todo correcto para bulk spread check.
"""
from __future__ import annotations

import sys, os, json
import logging
logging.basicConfig(level=logging.WARNING)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from py_clob_client_v2.client import ClobClient
from py_clob_client_v2.clob_types import BookParams
from config.settings import settings
from datetime import datetime, UTC

client = ClobClient(
    host=settings.polymarket_clob_url or "https://clob.polymarket.com",
    chain_id=137,
)


def get_sampling_active_tokens() -> list[tuple[str, float]]:
    raw = client.get_sampling_simplified_markets()
    all_markets = raw if isinstance(raw, list) else raw.get("data", [])
    tokens = []
    for m in all_markets:
        if not m.get("accepting_orders") or m.get("closed"):
            continue
        for t in m.get("tokens", []):
            if t.get("outcome") == "Yes":
                tokens.append((t["token_id"], float(t.get("price", 0.5))))
    return tokens


def main():
    print(f"Hora UTC: {datetime.now(UTC).strftime('%H:%M:%S')}\n")

    tokens = get_sampling_active_tokens()
    print(f"Sampling markets activos: {len(tokens)} tokens YES\n")

    if not tokens:
        print("No hay tokens activos.")
        return

    # get_prices bulk â€” BUY y SELL para calcular spread
    # Procesar en batches de 20
    BATCH = 20
    all_results = []

    for batch_start in range(0, min(len(tokens), 100), BATCH):
        batch = tokens[batch_start:batch_start + BATCH]
        tids = [t[0] for t in batch]

        buy_params = [BookParams(token_id=tid, side="BUY") for tid in tids]
        sell_params = [BookParams(token_id=tid, side="SELL") for tid in tids]

        try:
            buys = client.get_prices(buy_params)
        except Exception as e:
            print(f"ERROR get_prices BUY batch {batch_start}: {e}")
            continue
        try:
            sells = client.get_prices(sell_params)
        except Exception as e:
            print(f"ERROR get_prices SELL batch {batch_start}: {e}")
            sells = {}

        for tid, gamma_price in batch:
            bid = float(buys.get(tid, {}).get("BUY", 0) or 0)
            ask = float(sells.get(tid, {}).get("SELL", 1) or 1)
            spread = ask - bid
            all_results.append({
                "token_id": tid,
                "gamma_price": gamma_price,
                "bid": bid,
                "ask": ask,
                "spread": spread,
            })

    # Ordenar por spread
    all_results.sort(key=lambda r: r["spread"])

    # DistribuciÃ³n
    brackets = [0.03, 0.05, 0.10, 0.15, 0.20, 0.30, 0.50]
    print("=== DistribuciÃ³n de spreads reales (get_prices BUY+SELL) ===")
    prev = 0.0
    for upper in brackets:
        count = sum(1 for r in all_results if prev < r["spread"] <= upper)
        bar = "â–ˆ" * count
        print(f"  â‰¤ {upper:.2f}  {bar} {count}")
        prev = upper
    count_high = sum(1 for r in all_results if r["spread"] > 0.50)
    print(f"  > 0.50  {'â–ˆ' * count_high} {count_high}")

    liquid = [r for r in all_results if r["spread"] <= 0.10]
    print(f"\n=== Mercados con spread â‰¤ 0.10 â€” {len(liquid)} ===")
    if liquid:
        print(f"  {'Spread':>7}  {'Bid':>6}  {'Ask':>6}  {'Gamma%':>7}  token_id (primeros 30 chars)")
        print(f"  {'-'*7}  {'-'*6}  {'-'*6}  {'-'*7}  {'-'*30}")
        for r in liquid[:20]:
            print(
                f"  {r['spread']:>7.4f}  {r['bid']:>6.3f}  {r['ask']:>6.3f}"
                f"  {r['gamma_price']:>7.3f}  {r['token_id'][:30]}..."
            )
    else:
        print("  Ninguno con spread â‰¤ 0.10")

    liquid15 = [r for r in all_results if r["spread"] <= 0.15]
    print(f"\nTotal con spread â‰¤ 0.15: {len(liquid15)}/{len(all_results)}")
    if all_results:
        print(f"Spread mÃ­nimo : {all_results[0]['spread']:.4f}")
        print(f"Spread promedio: {sum(r['spread'] for r in all_results)/len(all_results):.4f}")


if __name__ == "__main__":
    main()
