import sys
sys.path.insert(0, '.')
from infrastructure.market.polymarket import _get_auth_client
from py_clob_client_v2.client import TradeParams

client = _get_auth_client()

# Ver estructura de un trade real para entender campos disponibles
trades = client.get_trades(params=TradeParams())
if trades:
    data = trades.get("data", trades) if isinstance(trades, dict) else trades
    if data:
        import json
        print("Ejemplo de trade fill:")
        print(json.dumps(data[0], indent=2))
    else:
        print("Sin trades")
else:
    print("Sin trades")
