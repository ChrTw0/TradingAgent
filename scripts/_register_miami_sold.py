"""Registra venta Miami Heat NO en DB.
Polymarket: vendido a 70c, entrada 59c, 5.1 contratos, +$3.56
"""
import sqlite3
from datetime import datetime, timezone

DB_PATH = "C:/Users/Tekim/Desktop/TradingAgent/proyecto/data/tradingagent.db"
TRADE_ID = "48dfd002b865210216afae02803b197188ac32af1100db8f28bad7845f62bf3c"
MARKET_ID = "25910066682251421075284936345910404466345137885479420345823778681471185145877"

FEES = 0.06
PNL_NET_POLY = 3.56

conn = sqlite3.connect(DB_PATH)
conn.execute("""
    INSERT INTO trade_results
        (trade_id, market_id, result, resolution_price, pnl_gross, pnl_net, fees_total, timestamp_resolution)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
""", (
    TRADE_ID, MARKET_ID, "WIN", 0.70,
    PNL_NET_POLY + FEES, PNL_NET_POLY, FEES,
    datetime.now(timezone.utc).isoformat(),
))
conn.execute("UPDATE trades SET status = 'CLOSED' WHERE trade_id = ?", (TRADE_ID,))
conn.commit()

row = conn.execute("SELECT result, pnl_net FROM trade_results WHERE trade_id = ?", (TRADE_ID,)).fetchone()
print("Registrado:", row)
conn.close()
