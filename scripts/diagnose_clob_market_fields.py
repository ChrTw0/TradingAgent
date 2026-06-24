"""Inspecciona los campos disponibles en get_sampling_simplified_markets
y tambiÃ©n prueba get_market() con un condition_id para ver quÃ© trae el CLOB."""
from __future__ import annotations

import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from py_clob_client_v2.client import ClobClient
from config.settings import settings

client = ClobClient(
    host=settings.polymarket_clob_url or "https://clob.polymarket.com",
    chain_id=137,
)

# 1. Ver todos los campos de un sampling market
print("=== get_sampling_simplified_markets â€” campos completos (1 mercado activo) ===")
raw = client.get_sampling_simplified_markets()
all_m = raw if isinstance(raw, list) else raw.get("data", [])
active = [m for m in all_m if m.get("accepting_orders") and not m.get("closed")]
if active:
    print(json.dumps(active[0], indent=2, default=str))
    sample_cid = active[0].get("condition_id")
else:
    print("No active found")
    sample_cid = None

# 2. get_market con condition_id
if sample_cid:
    print(f"\n=== get_market(condition_id={sample_cid[:20]}...) ===")
    try:
        r = client.get_market(condition_id=sample_cid)
        print(json.dumps(r, indent=2, default=str))
    except Exception as e:
        print(f"ERROR get_market: {e}")

# 3. Gamma API directa con condition_id â€” ver campos raw
print(f"\n=== Gamma /markets?condition_id raw ===")
import httpx, asyncio

async def check_gamma(cid):
    async with httpx.AsyncClient(timeout=10.0) as c:
        r = await c.get("https://gamma-api.polymarket.com/markets", params={"condition_id": cid})
        data = r.json()
        markets = data if isinstance(data, list) else data.get("data", [])
        if markets:
            m = markets[0]
            print(f"question: {m.get('question','')[:60]}")
            print(f"volume24hr: {m.get('volume24hr')}")
            print(f"volume: {m.get('volume')}")
            print(f"liquidityNum: {m.get('liquidityNum')}")
            print(f"liquidity: {m.get('liquidity')}")
            print(f"endDate: {m.get('endDate')}")
            print(f"active: {m.get('active')}")
            print(f"closed: {m.get('closed')}")
        else:
            print("No market found in Gamma for this condition_id")

if sample_cid:
    asyncio.run(check_gamma(sample_cid))

# 4. Probar con un condition_id de los 331 sin question â€” ver si Gamma tiene algo
print(f"\n=== Gamma /events?condition_id ===")
async def check_gamma_events(cid):
    async with httpx.AsyncClient(timeout=10.0) as c:
        r = await c.get("https://gamma-api.polymarket.com/events", params={"condition_id": cid})
        data = r.json()
        events = data if isinstance(data, list) else data.get("data", [])
        print(f"Events found: {len(events)}")
        if events:
            e = events[0]
            print(f"title: {e.get('title','')[:60]}")
            print(f"slug: {e.get('slug','')[:60]}")
            for mkt in e.get("markets", [])[:2]:
                print(f"  market question: {mkt.get('question','')[:60]}")
                print(f"  market volume24hr: {mkt.get('volume24hr')}")

if sample_cid:
    asyncio.run(check_gamma_events(sample_cid))
