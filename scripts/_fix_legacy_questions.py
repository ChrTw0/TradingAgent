"""Actualiza market_question de los 3 trades legacy que quedaron vacios."""
import sys
sys.path.insert(0, '.')
from infrastructure.db.sqlite import get_db

UPDATES = [
    (
        "431b53484004e9abd5b3d7212733de62844af9dd7073ffccd6d6a333e8c18630",
        "No change in Bank of Japan's interest rates after the April 2026 meeting?",
    ),
    (
        "8d9e90e217c9059fd3d649cf879e00e1dc4192407a6332ad281960dea566b27f",
        "Will United Left (BSP) win at least one seat in the 2026 Bulgarian parliamentary election?",
    ),
    (
        "b7b512e308494fad5d6432eee6b8b08e322458682117607fdbf6724466ecff3a",
        "Will Rumen Radev be the next prime minister of Bulgaria after the 2026 parliamentary election?",
    ),
]

def main():
    with get_db() as conn:
        for trade_id, question in UPDATES:
            conn.execute(
                "UPDATE trades SET market_question = ? WHERE trade_id = ?",
                (question, trade_id)
            )
            print(f"OK: {trade_id[:8]} -> '{question[:60]}'")

    print()
    print("Posiciones abiertas con question:")
    with get_db() as conn:
        rows = conn.execute("""
            SELECT t.trade_id, t.action, t.entry_price, t.market_question
            FROM trades t
            LEFT JOIN trade_results r ON t.trade_id = r.trade_id
            WHERE t.status = 'EXECUTED' AND r.trade_id IS NULL
            ORDER BY t.timestamp_entry DESC
        """).fetchall()
        for r in rows:
            q = r['market_question'] or '[EMPTY]'
            print(f"  {r['trade_id'][:8]} {r['action']} {r['entry_price']} '{q[:55]}'")

if __name__ == "__main__":
    main()
