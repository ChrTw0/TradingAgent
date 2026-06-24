"""Verifica trades recientes en Polymarket y estado de la DB."""
import asyncio, sys
sys.path.insert(0, '.')
import sqlite3

async def main():
    # Ver todos los trades en DB incluyendo los de hoy
    conn = sqlite3.connect('data/tradingagent.db')
    conn.row_factory = sqlite3.Row

    print('=== TODOS LOS TRADES HOY ===')
    rows = conn.execute("""
        SELECT t.trade_id, t.market_id, t.action, t.entry_price, t.sizing_usdc,
               t.status, t.abort_reason, t.timestamp_entry, t.market_question
        FROM trades t
        WHERE date(t.timestamp_entry) >= '2026-04-11'
        ORDER BY t.timestamp_entry DESC
    """).fetchall()
    for r in rows:
        print(dict(r))

    print()
    print('=== TRADES EJECUTADOS SIN RESULTADO (TODOS) ===')
    rows2 = conn.execute("""
        SELECT t.trade_id, t.market_id, t.action, t.entry_price, t.sizing_usdc,
               t.status, t.timestamp_entry, t.market_question
        FROM trades t
        LEFT JOIN trade_results r ON t.trade_id = r.trade_id
        WHERE t.status = 'EXECUTED' AND r.trade_id IS NULL
        ORDER BY t.timestamp_entry DESC
    """).fetchall()
    for r in rows2:
        d = dict(r)
        print(f"  {d['trade_id'][:8]} {d['action']} entry={d['entry_price']} size={d['sizing_usdc']} q='{d['market_question'][:40]}'")

    conn.close()

asyncio.run(main())
