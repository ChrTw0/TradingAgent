"""Busca el mercado de inflación Argentina en Polymarket para ver su question exacta."""
from __future__ import annotations

import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import httpx, asyncio

async def main():
    async with httpx.AsyncClient(timeout=15.0) as c:
        # Buscar por slug/question en Gamma
        print("=== Buscando en Gamma por 'Argentina inflation' ===")
        r = await c.get(
            "https://gamma-api.polymarket.com/markets",
            params={"q": "Argentina inflation", "limit": 10},
        )
        data = r.json()
        markets = data if isinstance(data, list) else data.get("markets", data.get("data", []))
        for m in markets:
            print(f"\nquestion: {m.get('question','')}")
            print(f"conditionId: {m.get('conditionId','')[:20]}...")
            print(f"marketType: {m.get('marketType','N/A')}")
            print(f"lowerBound: {m.get('lowerBound','N/A')}")
            print(f"upperBound: {m.get('upperBound','N/A')}")
            print(f"groupItemTitle: {m.get('groupItemTitle','N/A')}")
            print(f"Claves: {list(m.keys())}")

        print("\n=== Buscando en Gamma por 'Argentina monthly inflation' ===")
        r2 = await c.get(
            "https://gamma-api.polymarket.com/markets",
            params={"q": "Argentina monthly inflation 2026", "limit": 10},
        )
        data2 = r2.json()
        markets2 = data2 if isinstance(data2, list) else data2.get("markets", data2.get("data", []))
        for m in markets2:
            print(f"\nquestion: {m.get('question','')}")
            print(f"conditionId: {m.get('conditionId','')[:20]}...")
            print(f"marketType: {m.get('marketType','N/A')}")
            print(f"lowerBound: {m.get('lowerBound','N/A')}")
            print(f"upperBound: {m.get('upperBound','N/A')}")
            print(f"groupItemTitle: {m.get('groupItemTitle','N/A')}")
            print(f"Claves: {list(m.keys())}")

        # Buscar también eventos relacionados
        print("\n=== Buscando eventos 'Argentina inflation' en Gamma ===")
        r3 = await c.get(
            "https://gamma-api.polymarket.com/events",
            params={"q": "Argentina inflation", "limit": 5},
        )
        data3 = r3.json()
        events = data3 if isinstance(data3, list) else data3.get("events", data3.get("data", []))
        for e in events:
            print(f"\ntitle: {e.get('title','')}")
            print(f"slug: {e.get('slug','')}")
            for mkt in e.get("markets", [])[:5]:
                print(f"  market question: {mkt.get('question','')}")
                print(f"  marketType: {mkt.get('marketType','N/A')}")
                print(f"  lowerBound: {mkt.get('lowerBound','N/A')}")
                print(f"  upperBound: {mkt.get('upperBound','N/A')}")
                print(f"  groupItemTitle: {mkt.get('groupItemTitle','N/A')}")
                print(f"  Claves: {list(mkt.keys())}")

asyncio.run(main())
