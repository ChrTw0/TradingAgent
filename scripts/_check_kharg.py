import sqlite3, sys
sys.path.insert(0, '.')

conn = sqlite3.connect('data/tradingagent.db')
conn.row_factory = sqlite3.Row

print('=== TRADES EJECUTADOS SIN RESULTADO ===')
rows = conn.execute("""
    SELECT t.trade_id, t.market_id, t.action, t.entry_price, t.sizing_usdc,
           t.estimated_probability, t.domain, t.resolution_date, t.cycle_id
    FROM trades t
    LEFT JOIN trade_results r ON t.trade_id = r.trade_id
    WHERE t.status = 'EXECUTED' AND r.trade_id IS NULL
    ORDER BY t.timestamp_entry
""").fetchall()
for r in rows:
    print(dict(r))

print()
print('=== BUSCAR KHARG (trade_id 5e657f69) ===')
rows2 = conn.execute("""
    SELECT t.trade_id, t.market_id, t.action, t.entry_price, t.sizing_usdc, t.status,
           r.result, r.pnl_net
    FROM trades t
    LEFT JOIN trade_results r ON t.trade_id = r.trade_id
    WHERE t.trade_id LIKE '%5e657f69%' OR t.market_id LIKE '%5e657f%'
""").fetchall()
for r in rows2:
    print(dict(r))

conn.close()
