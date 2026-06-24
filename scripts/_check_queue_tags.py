"""Muestra los tags de los mercados actualmente en la cola y los trades abiertos.
Sirve para entender qué tags reales devuelve el CLOB scanner.
"""
import sys, os, sqlite3, json
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

DB = "C:/Users/Tekim/Desktop/TradingAgent/proyecto/data/tradingagent.db"
conn = sqlite3.connect(DB)
conn.row_factory = sqlite3.Row

print("=== TRADES ABIERTOS — tags en DB ===")
rows = conn.execute("""
    SELECT t.trade_id, t.action, t.entry_price, t.market_id
    FROM trades t
    LEFT JOIN trade_results r ON t.trade_id = r.trade_id
    WHERE t.status = 'EXECUTED' AND r.trade_id IS NULL
""").fetchall()
for r in rows:
    print(f"\ntrade={r['trade_id'][:8]} action={r['action']} entry={r['entry_price']}")
    print(f"  market_id={r['market_id'][:30]}...")

print("\n\n=== COLA ACTIVA — tags por mercado ===")
rows = conn.execute("""
    SELECT question, tags, days_to_resolution, scanned_at, status
    FROM candidate_queue
    ORDER BY scanned_at DESC
    LIMIT 30
""").fetchall()

all_tags = set()
for r in rows:
    tags = json.loads(r['tags']) if r['tags'] else []
    all_tags.update(tags)
    print(f"\nQ: {r['question'][:70]}")
    print(f"   tags: {tags}")
    print(f"   days={r['days_to_resolution']:.1f} | status={r['status']}")

print("\n\n=== TODOS LOS TAGS ÚNICOS VISTOS ===")
for t in sorted(all_tags):
    print(f"  {t!r}")
