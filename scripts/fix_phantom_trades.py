"""Marca como ABORTED los trades que estÃ¡n en la DB como EXECUTED
pero nunca se llenaron en Polymarket (Ã³rdenes GTD expiradas).
"""
import sys
sys.path.insert(0, '.')
from infrastructure.db.sqlite import get_db
from py_clob_client_v2.client import TradeParams
from infrastructure.market.polymarket import _get_auth_client

client = _get_auth_client()

trades = client.get_trades(params=TradeParams())
data = trades.get("data", trades) if isinstance(trades, dict) else trades
filled_asset_ids = {t["asset_id"] for t in data if t.get("status") == "CONFIRMED"}
print(f"Fills reales en Polymarket: {len(filled_asset_ids)}")

with get_db() as conn:
    rows = conn.execute("""
        SELECT trade_id, market_id, action, entry_price, sizing_usdc
        FROM trades WHERE status = 'EXECUTED'
    """).fetchall()

    phantom = [r for r in rows if r["market_id"] not in filled_asset_ids]
    print(f"Trades fantasma a corregir: {len(phantom)}")

    for r in phantom:
        print(f"  ABORTED: {r['trade_id'][:12]} | {r['action']} @ {r['entry_price']}")
        conn.execute("""
            UPDATE trades
            SET status = 'ABORTED',
                abort_reason = 'GTD order expired â€” no fill confirmed in Polymarket'
            WHERE trade_id = ?
        """, (r["trade_id"],))
    conn.commit()

print("Listo.")
