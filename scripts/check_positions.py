import asyncio, sys
sys.path.insert(0, '.')
from infrastructure.market.polymarket import get_clob_price
from infrastructure.db.sqlite import get_db

async def main():
    with get_db() as conn:
        rows = conn.execute("""
            SELECT t.trade_id, t.action, t.entry_price, t.sizing_usdc, t.market_id, t.timestamp_entry
            FROM trades t
            LEFT JOIN trade_results r ON t.trade_id = r.trade_id
            WHERE t.status = 'EXECUTED' AND r.trade_id IS NULL
            ORDER BY t.timestamp_entry
        """).fetchall()

    print(f"{'Mercado':<14} {'Acción':<6} {'Entry':>6} {'Actual':>6} {'PnL%':>7} {'USDC':>5}")
    print("-" * 55)
    total_pnl = 0.0
    for r in rows:
        mid = r["market_id"]
        action = r["action"]
        entry = r["entry_price"]
        sizing = r["sizing_usdc"]
        try:
            book = await get_clob_price(mid)
            current = book.mid_price
            pnl_pct = (current - entry) / entry * 100
            pnl_usdc = sizing * pnl_pct / 100
            total_pnl += pnl_usdc
            print(f"{mid[:12]:<14} {action:<6} {entry:>6.3f} {current:>6.3f} {pnl_pct:>+6.1f}% {pnl_usdc:>+5.2f}")
        except Exception as e:
            print(f"{mid[:12]:<14} {action:<6} {entry:>6.3f}  error: {e}")
    print("-" * 55)
    print(f"{'PnL total no realizado':>46} {total_pnl:>+5.2f} USDC")

asyncio.run(main())
