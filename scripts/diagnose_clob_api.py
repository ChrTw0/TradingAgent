"""Inspecciona mÃ©todos del CLOB que no estamos usando:
get_simplified_markets, get_spread, get_last_trade_price, get_spreads
"""
from __future__ import annotations

import sys, os, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from py_clob_client_v2.client import ClobClient
from config.settings import settings

client = ClobClient(
    host=settings.polymarket_clob_url or "https://clob.polymarket.com",
    chain_id=137,
)

# Token IDs del mercado Chelsea (mayor volumen, del diagnÃ³stico anterior)
CHELSEA_YES = "4734042497442858120220579084209162734274921804273685518501720660121256784098"
CHELSEA_NO  = "13665856474824246252882373981735747012808966011418599989960226198773124694185"

print("=== get_spread (YES token) ===")
try:
    r = client.get_spread(token_id=CHELSEA_YES)
    print(json.dumps(r, default=str, indent=2))
except Exception as e:
    print(f"ERROR: {e}")

print("\n=== get_last_trade_price (YES token) ===")
try:
    r = client.get_last_trade_price(token_id=CHELSEA_YES)
    print(json.dumps(r, default=str, indent=2))
except Exception as e:
    print(f"ERROR: {e}")

print("\n=== get_midpoint (YES token) ===")
try:
    r = client.get_midpoint(token_id=CHELSEA_YES)
    print(json.dumps(r, default=str, indent=2))
except Exception as e:
    print(f"ERROR: {e}")

print("\n=== get_simplified_markets (primeros 3) ===")
try:
    r = client.get_simplified_markets()
    data = r if isinstance(r, list) else r.get("data", [])
    print(f"Total: {len(data)}")
    for m in data[:3]:
        print(json.dumps(m, default=str, indent=2))
        print("---")
except Exception as e:
    print(f"ERROR: {e}")

print("\n=== get_sampling_simplified_markets (primeros 3) ===")
try:
    r = client.get_sampling_simplified_markets()
    data = r if isinstance(r, list) else r.get("data", [])
    print(f"Total: {len(data)}")
    for m in data[:3]:
        print(json.dumps(m, default=str, indent=2))
        print("---")
except Exception as e:
    print(f"ERROR: {e}")
