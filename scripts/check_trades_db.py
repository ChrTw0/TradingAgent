import sys
sys.path.insert(0, '.')
from infrastructure.db.sqlite import get_db

with get_db() as conn:
    rows = conn.execute("""
        SELECT trade_id, market_id, action, entry_price, sizing_usdc, status, abort_reason, timestamp_entry
        FROM trades
        ORDER BY timestamp_entry
    """).fetchall()

print(f"{'trade_id':<12} {'market_id':<14} {'action':<6} {'price':>6} {'usdc':>5} {'status':<10} {'abort_reason'}")
print("-" * 90)
for r in rows:
    print(f"{r['trade_id'][:10]:<12} {r['market_id'][:12]:<14} {r['action']:<6} {r['entry_price']:>6.3f} {r['sizing_usdc']:>5.1f} {r['status']:<10} {r['abort_reason'] or ''}")
