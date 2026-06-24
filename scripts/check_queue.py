import sys
sys.path.insert(0, '.')
from infrastructure.db.sqlite import get_db

with get_db() as conn:
    rows = conn.execute("""
        SELECT status, COUNT(*) as n FROM candidate_queue GROUP BY status
    """).fetchall()
    print("Estado de la cola:")
    for r in rows:
        print(f"  {r['status']}: {r['n']}")

    total = conn.execute("SELECT COUNT(*) as n FROM candidate_queue").fetchone()
    print(f"  Total: {total['n']}")
