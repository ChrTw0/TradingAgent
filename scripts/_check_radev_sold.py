import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from infrastructure.db.sqlite import get_db

with get_db() as conn:
    row = conn.execute("""
        SELECT trade_id, status, entry_price, sizing_usdc
        FROM trades
        WHERE trade_id LIKE '30d92341%'
    """).fetchone()
    print("Trade Radev:", dict(row) if row else "NO ENCONTRADO")

    result = conn.execute("""
        SELECT * FROM trade_results WHERE trade_id LIKE '30d92341%'
    """).fetchone()
    print("Result Radev:", dict(result) if result else "SIN RESULTADO REGISTRADO")
