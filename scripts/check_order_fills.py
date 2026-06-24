import asyncio, sys
sys.path.insert(0, '.')
from infrastructure.market.polymarket import _get_auth_client
from py_clob_client_v2.client import TradeParams

async def main():
    client = _get_auth_client()
    trades = client.get_trades(params=TradeParams())
    if not trades:
        print("No se encontraron fills en Polymarket")
        return
    print(f"{'market_id':<20} {'side':<6} {'price':>6} {'size':>6} {'status':<12} {'created'}")
    print("-" * 80)
    for t in trades.get("data", trades) if isinstance(trades, dict) else trades:
        print(f"{str(t.get('market',''))[:18]:<20} {t.get('side',''):<6} {float(t.get('price',0)):>6.3f} {float(t.get('size',0)):>6.2f} {t.get('status',''):<12} {t.get('created_at','')[:19]}")

asyncio.run(main())
