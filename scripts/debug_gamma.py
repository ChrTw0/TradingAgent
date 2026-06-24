"""Debug: inspecciona la estructura real de los mercados de Gamma API."""
from __future__ import annotations

import asyncio
import json
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from infrastructure.market.gamma import fetch_active_markets


async def main() -> None:
    markets = await fetch_active_markets()

    # Muestra los primeros 3 mercados con todos sus campos
    print("=== ESTRUCTURA DE UN MERCADO ===\n")
    for m in markets[:3]:
        print(json.dumps(m, indent=2, default=str))
        print("-" * 60)

    # Muestra qué campos tienen los mercados con días bajos
    print("\n=== CAMPOS DE FECHAS/VOLUMEN EN TODOS LOS MERCADOS ===")
    keys_seen = set()
    for m in markets:
        keys_seen.update(m.keys())
    date_keys = [k for k in sorted(keys_seen) if any(x in k.lower() for x in ["date", "end", "volume", "liquidity", "close", "expir"])]
    print("Campos relevantes encontrados:", date_keys)


if __name__ == "__main__":
    asyncio.run(main())
