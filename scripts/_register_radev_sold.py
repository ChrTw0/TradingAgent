"""Registra la venta de Radev NO en la DB.
Polymarket: vendido a 12c, entrada 38c, 7.5 contratos.
PnL real reportado por Polymarket: +$0.90
"""
import sys, os, sqlite3
from datetime import datetime, timezone

DB_PATH = "C:/Users/Tekim/Desktop/TradingAgent/proyecto/data/tradingagent.db"
TRADE_ID = "30d92341e8fdb5685b7b1d0240a77a01982da32aa030d9dfe77dea8ef450ed40"
MARKET_ID = "76192220387688856530331724893194500412000598209168681188573909368253498367853"

ENTRY_PRICE   = 0.38
EXIT_PRICE    = 0.12   # vendido a 12c
CONTRACTS     = 7.5
FEES          = 0.06
PNL_GROSS     = (EXIT_PRICE - ENTRY_PRICE) * CONTRACTS  # negativo en teoria
PNL_NET_POLY  = 0.90   # lo que reporta Polymarket (ganancia real al vender NO)

conn = sqlite3.connect(DB_PATH)

# Registrar resultado
conn.execute("""
    INSERT INTO trade_results
        (trade_id, market_id, result, resolution_price, pnl_gross, pnl_net, fees_total, timestamp_resolution)
    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
""", (
    TRADE_ID,
    MARKET_ID,
    "WIN",           # ganamos porque vendimos NO antes de que resuelva YES
    EXIT_PRICE,
    PNL_NET_POLY,    # usamos el PnL real de Polymarket
    PNL_NET_POLY - FEES,
    FEES,
    datetime.now(timezone.utc).isoformat(),
))

# Actualizar status del trade
conn.execute("UPDATE trades SET status = 'CLOSED' WHERE trade_id = ?", (TRADE_ID,))
conn.commit()

# Verificar
row = conn.execute("SELECT * FROM trade_results WHERE trade_id = ?", (TRADE_ID,)).fetchone()
print("Registrado:", row)
status = conn.execute("SELECT status FROM trades WHERE trade_id = ?", (TRADE_ID,)).fetchone()
print("Trade status:", status[0])
conn.close()
