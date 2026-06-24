import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from infrastructure.db.sqlite import get_db
from datetime import datetime, UTC

TRADE_ID  = "0bc8c2918a49a295f7a0d0b3a4e599786b5b5d3e1dae5edd33b6a9525a074820"
MARKET_ID = "4999738999570882868980590148352846205066876905755920761575786200158980011107"
EXIT_PRICE = 0.69
PROCEEDS   = 11.14
SIZING     = 5.97
PNL_NET    = round(PROCEEDS - SIZING, 4)  # +5.17

with get_db() as conn:
    # Verificar que no existe ya
    existing = conn.execute(
        "SELECT trade_id FROM trade_results WHERE trade_id = ?", (TRADE_ID,)
    ).fetchone()
    if existing:
        print("Ya registrado:", existing)
    else:
        conn.execute("""
            INSERT INTO trade_results
                (trade_id, market_id, result, resolution_price, pnl_gross, pnl_net, fees_total, timestamp_resolution)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (TRADE_ID, MARKET_ID, "WIN", EXIT_PRICE, PNL_NET, PNL_NET, 0.0, datetime.now(UTC).isoformat()))
        print(f"Registrado | trade_id={TRADE_ID[:16]}... | result=WIN | pnl_net={PNL_NET} | exit_price={EXIT_PRICE}")

with get_db() as conn:
    row = conn.execute("""
        SELECT t.trade_id, t.entry_price, t.sizing_usdc, r.result, r.pnl_net, r.resolution_price
        FROM trades t JOIN trade_results r ON t.trade_id = r.trade_id
        WHERE t.trade_id = ?
    """, (TRADE_ID,)).fetchone()
    print(dict(row))
