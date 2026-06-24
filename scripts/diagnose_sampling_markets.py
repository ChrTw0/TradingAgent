"""Explora get_sampling_simplified_markets del CLOB.

Busca mercados con accepting_orders=True, cruza con Gamma para obtener
la pregunta, y verifica el spread real.
"""
from __future__ import annotations

import asyncio
import sys
import os
import json
import logging

logging.basicConfig(level=logging.WARNING)
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import httpx
from py_clob_client_v2.client import ClobClient
from config.settings import settings


def get_client() -> ClobClient:
    return ClobClient(
        host=settings.polymarket_clob_url or "https://clob.polymarket.com",
        chain_id=137,
    )


async def get_gamma_market_info(condition_ids: list[str]) -> dict[str, dict]:
    """Cruza condition_ids con Gamma API para obtener question, volume, etc."""
    url = "https://gamma-api.polymarket.com/markets"
    result = {}
    # Gamma acepta condition_id como filtro
    async with httpx.AsyncClient(timeout=15.0) as client:
        for cid in condition_ids[:20]:  # solo primeros 20 para no saturar
            try:
                r = await client.get(url, params={"condition_id": cid})
                data = r.json()
                markets = data if isinstance(data, list) else data.get("data", [])
                if markets:
                    m = markets[0]
                    result[cid] = {
                        "question": m.get("question") or m.get("groupItemTitle", ""),
                        "volume24hr": m.get("volume24hr", 0),
                        "endDate": m.get("endDate", ""),
                    }
            except Exception:
                pass
    return result


async def main():
    client = get_client()

    print("Fetching get_sampling_simplified_markets...")
    raw = client.get_sampling_simplified_markets()
    all_markets = raw if isinstance(raw, list) else raw.get("data", [])
    print(f"Total mercados: {len(all_markets)}")

    # Filtrar solo los activos con accepting_orders=True
    active = [m for m in all_markets if m.get("accepting_orders") and not m.get("closed")]
    print(f"Activos y aceptando Ã³rdenes: {len(active)}")

    # Mostrar distribuciÃ³n de precios YES
    price_ranges = {"0.02-0.08": 0, "0.08-0.20": 0, "0.20-0.80": 0, "0.80-0.92": 0, "0.92-0.98": 0, "otros": 0}
    for m in active:
        tokens = m.get("tokens", [])
        yes_token = next((t for t in tokens if t.get("outcome") == "Yes"), None)
        if yes_token:
            p = float(yes_token.get("price", 0.5))
            if 0.02 <= p <= 0.08:
                price_ranges["0.02-0.08"] += 1
            elif 0.08 < p <= 0.20:
                price_ranges["0.08-0.20"] += 1
            elif 0.20 < p <= 0.80:
                price_ranges["0.20-0.80"] += 1
            elif 0.80 < p <= 0.92:
                price_ranges["0.80-0.92"] += 1
            elif 0.92 < p <= 0.98:
                price_ranges["0.92-0.98"] += 1
            else:
                price_ranges["otros"] += 1

    print("\n=== DistribuciÃ³n de precios YES ===")
    for rng, cnt in price_ranges.items():
        bar = "â–ˆ" * cnt
        print(f"  {rng}: {bar} {cnt}")

    # Mostrar primeros 10 activos con sus token_ids
    print("\n=== Primeros 10 mercados activos ===")
    condition_ids = []
    for i, m in enumerate(active[:10]):
        tokens = m.get("tokens", [])
        yes_token = next((t for t in tokens if t.get("outcome") == "Yes"), None)
        no_token = next((t for t in tokens if t.get("outcome") == "No"), None)
        cid = m.get("condition_id", "")
        condition_ids.append(cid)
        rewards = m.get("rewards", {})
        print(f"\n[{i+1}] condition_id: {cid[:20]}...")
        print(f"  max_spread: {rewards.get('max_spread')}  min_size: {rewards.get('min_size')}")
        if yes_token:
            print(f"  YES: price={yes_token['price']}  token_id={yes_token['token_id'][:30]}...")
        if no_token:
            print(f"  NO:  price={no_token['price']}  token_id={no_token['token_id'][:30]}...")

    # Cruzar con Gamma para ver las preguntas
    print("\n=== Cruzando con Gamma API (condition_id) ===")
    gamma_info = await get_gamma_market_info(condition_ids)
    for i, cid in enumerate(condition_ids):
        info = gamma_info.get(cid)
        if info:
            print(f"[{i+1}] {info['question'][:65]} | vol24h={info['volume24hr']} | end={info['endDate'][:10]}")
        else:
            print(f"[{i+1}] {cid[:20]}... â†’ no encontrado en Gamma")

    # Verificar spread CLOB real en los primeros 5
    print("\n=== Spread CLOB real (primeros 5 activos) ===")
    from infrastructure.market.polymarket import get_order_book
    for i, m in enumerate(active[:5]):
        tokens = m.get("tokens", [])
        yes_token = next((t for t in tokens if t.get("outcome") == "Yes"), None)
        if yes_token:
            tid = yes_token["token_id"]
            try:
                book = await get_order_book(tid)
                print(f"[{i+1}] spread={book.spread:.4f}  bid={book.best_bid:.3f}  ask={book.best_ask:.3f}  liq={book.total_liquidity_usdc:.0f} USDC")
            except Exception as e:
                print(f"[{i+1}] ERROR: {e}")


if __name__ == "__main__":
    asyncio.run(main())
