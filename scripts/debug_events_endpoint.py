"""Debug temporal — inspecciona estructura del endpoint /events de Gamma API.

Objetivo: confirmar que sub-markets tienen los campos requeridos por el scanner.

Uso:
    conda activate tradingagent
    cd proyecto
    python scripts/debug_events_endpoint.py
"""
from __future__ import annotations

import asyncio
import json
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import httpx

_GAMMA_URL = "https://gamma-api.polymarket.com"

# Campos que el scanner necesita de cada market
REQUIRED_FIELDS = [
    "id", "question", "bestBid", "bestAsk", "outcomePrices",
    "volume24hr", "liquidityNum", "liquidity", "spread",
    "endDate", "endDateIso", "clobTokenIds",
]


async def main() -> None:
    print("=" * 70)
    print("DEBUG — /events: verificar campos requeridos en sub-markets")
    print("=" * 70)

    async with httpx.AsyncClient(timeout=15.0) as client:

        # Fetch con limit alto para tener buena muestra
        resp = await client.get(
            f"{_GAMMA_URL}/events",
            params={"active": "true", "closed": "false", "limit": 100},
        )
        resp.raise_for_status()
        events = resp.json()
        if not isinstance(events, list):
            events = events.get("data", [])

        print(f"\n{len(events)} eventos obtenidos")

        # Recolectar todos los sub-markets
        all_sub_markets = []
        for e in events:
            tags = [t["label"] for t in (e.get("tags") or []) if t.get("label")]
            for m in e.get("markets", []):
                m["_event_tags"] = tags  # inyectar tags del evento
                all_sub_markets.append(m)

        print(f"{len(all_sub_markets)} sub-markets totales en esos eventos")

        # ── 1. Verificar campos requeridos ──
        print("\n[1] Presencia de campos requeridos en sub-markets:")
        for field in REQUIRED_FIELDS:
            count = sum(1 for m in all_sub_markets if m.get(field) is not None)
            pct = count / len(all_sub_markets) * 100 if all_sub_markets else 0
            status = "✓" if pct > 80 else "⚠"
            print(f"  {status} {field:20s}: {count:4d}/{len(all_sub_markets)} ({pct:.0f}%)")

        # ── 2. Mostrar un sub-market con todos sus valores ──
        print("\n[2] Primer sub-market — valores de campos requeridos:")
        if all_sub_markets:
            m = all_sub_markets[0]
            for field in REQUIRED_FIELDS + ["_event_tags"]:
                print(f"  {field}: {m.get(field)!r}")

        # ── 3. Comparar totales: /markets vs /events sub-markets ──
        print("\n[3] Cobertura: /events limit=100 → sub-markets vs /markets limit=500")
        print(f"  Sub-markets de /events (100 eventos): {len(all_sub_markets)}")
        print(f"  (Para comparar: /markets limit=500 retorna ~997 mercados)")

        # ── 4. Tags en los sub-markets ──
        print("\n[4] Tags inyectados en sub-markets (via evento padre):")
        with_tags = [m for m in all_sub_markets if m.get("_event_tags")]
        without_tags = [m for m in all_sub_markets if not m.get("_event_tags")]
        print(f"  Con tags   : {len(with_tags)}")
        print(f"  Sin tags   : {len(without_tags)}")

        # Ejemplos con tags deportivos
        sports_labels = {"Sports", "Soccer", "Football", "Basketball", "Tennis", "Baseball"}
        sports_markets = [
            m for m in all_sub_markets
            if sports_labels & set(m.get("_event_tags", []))
        ]
        print(f"\n  Sub-markets con tags deportivos: {len(sports_markets)}")
        for m in sports_markets[:5]:
            print(f"    - [{', '.join(m['_event_tags'])}] {m.get('question', '')[:65]}")

        # ── 5. Verificar paginación — ¿hay más eventos? ──
        print("\n[5] Paginación de /events:")
        print(f"  Recibidos con limit=100: {len(events)}")
        print(f"  ¿Necesitamos paginar para cubrir los ~997 markets?")
        avg_markets_per_event = len(all_sub_markets) / len(events) if events else 0
        estimated_events_needed = 997 / avg_markets_per_event if avg_markets_per_event else 0
        print(f"  Promedio markets/evento: {avg_markets_per_event:.1f}")
        print(f"  Eventos estimados para cubrir 997 markets: ~{estimated_events_needed:.0f}")

    print("\n" + "=" * 70)
    print("DEBUG COMPLETO")
    print("=" * 70)


if __name__ == "__main__":
    asyncio.run(main())
