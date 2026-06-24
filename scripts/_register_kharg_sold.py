"""Registra la venta manual de Kharg Island YES @ 7c."""
import sqlite3
from datetime import datetime, timezone

TRADE_ID = '5e657f692f5bee5c67fc852fbdfdbb9ee37e30a4d88c80982e06f57ce3776187'
MARKET_ID = '48330259967430438453333733278772415760012740650853887104577138951826512864667'

entry_price = 0.23
sell_price = 0.07
sizing_usdc = 2.9992
contracts = round(sizing_usdc / entry_price, 2)
pnl_net = round((sell_price - entry_price) * contracts, 4)
pnl_gross = pnl_net  # fees ya contabilizados en entrada
fees_total = 0.0

print(f"Contratos: {contracts}")
print(f"Sell price: {sell_price}")
print(f"PnL neto: {pnl_net:.4f} USDC")

conn = sqlite3.connect('data/tradingagent.db')

# Verificar que no hay resultado ya registrado
existing = conn.execute(
    "SELECT * FROM trade_results WHERE trade_id = ?", (TRADE_ID,)
).fetchone()
if existing:
    print("ERROR: ya existe un resultado para este trade_id")
    conn.close()
    exit(1)

conn.execute("""
    INSERT INTO trade_results
        (trade_id, market_id, result, resolution_price, pnl_gross, pnl_net, fees_total, timestamp_resolution)
    VALUES (?, ?, 'LOSS', ?, ?, ?, ?, ?)
""", (
    TRADE_ID,
    MARKET_ID,
    sell_price,
    pnl_gross,
    pnl_net,
    fees_total,
    datetime.now(timezone.utc).isoformat(),
))
conn.commit()
print("Resultado registrado: LOSS")

# Verificar
row = conn.execute(
    "SELECT * FROM trade_results WHERE trade_id = ?", (TRADE_ID,)
).fetchone()
print(f"DB: {dict(zip([d[0] for d in conn.execute('SELECT * FROM trade_results WHERE 1=0').description or []], []))}")
print("OK:", row)
conn.close()
