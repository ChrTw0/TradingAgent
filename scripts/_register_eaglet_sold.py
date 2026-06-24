import sqlite3
from datetime import datetime, timezone

DB = "C:/Users/Tekim/Desktop/TradingAgent/proyecto/data/tradingagent.db"
TRADE_ID = "63f6d5fc8912b109ba5e94c6ec2ebfb1c3ffa4634617d421432529cbc0759491"
MARKET_ID = "61362005989261358003507166106230951111279190175126000615739954691883653421739"

# entry 22c, sold 8c, 13.1 contratos
# Polymarket muestra: comprado -$3.00, vendido +$1.00 => PnL neto = -$2.00
EXIT_PRICE = 0.08
CONTRACTS  = 13.1
PNL_NET    = -2.00
FEES       = 0.06

conn = sqlite3.connect(DB)
conn.execute("""
    INSERT INTO trade_results
        (trade_id, market_id, result, resolution_price, pnl_gross, pnl_net, fees_total, timestamp_resolution)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
""", (TRADE_ID, MARKET_ID, "LOSS", EXIT_PRICE,
      PNL_NET + FEES, PNL_NET, FEES,
      datetime.now(timezone.utc).isoformat()))
conn.execute("UPDATE trades SET status='CLOSED' WHERE trade_id=?", (TRADE_ID,))
conn.commit()

row = conn.execute("SELECT result, pnl_net FROM trade_results WHERE trade_id=?", (TRADE_ID,)).fetchone()
print("Registrado:", row)
conn.close()
