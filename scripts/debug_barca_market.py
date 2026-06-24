"""Debug temporal — busca el mercado FC Barcelona win on 2026-03-18 en la API."""
from __future__ import annotations
import asyncio, sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from infrastructure.market.gamma import fetch_active_markets, parse_tags
from phase1.domain.router import classify_domain


async def main() -> None:
    markets = await fetch_active_markets()
    print(f"{len(markets)} mercados totales\n")

    # Buscar mercados de Barcelona
    barca = [m for m in markets if "barcelona" in (m.get("question") or "").lower()]
    print(f"Mercados con 'barcelona': {len(barca)}\n")
    for m in barca:
        q = m.get("question", "")
        tags = parse_tags(m)
        domain = classify_domain(tags, q)
        print(f"  Q: {q}")
        print(f"  tags: {tags}")
        print(f"  domain: {domain.value}")
        print()


if __name__ == "__main__":
    asyncio.run(main())
