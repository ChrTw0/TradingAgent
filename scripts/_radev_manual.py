"""Marca el trade Radev NO como MANUAL para excluirlo del recovery monitor.
El trade sigue en DB — se gestiona manualmente hasta el 19 abril.
Para revertir: cambiar status de vuelta a 'EXECUTED'.
"""
import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from infrastructure.db.sqlite import get_db

TRADE_ID = "30d92341e8fdb5685b7b1d0240a77a01982da32aa030d9dfe77dea8ef450ed40"

with get_db() as conn:
    row = conn.execute("SELECT trade_id, status, entry_price, sizing_usdc FROM trades WHERE trade_id = ?", (TRADE_ID,)).fetchone()
    if not row:
        print("ERROR: trade no encontrado")
    else:
        print(f"Antes: {dict(row)}")
        conn.execute("UPDATE trades SET status = 'MANUAL' WHERE trade_id = ?", (TRADE_ID,))
        row2 = conn.execute("SELECT trade_id, status FROM trades WHERE trade_id = ?", (TRADE_ID,)).fetchone()
        print(f"Despues: {dict(row2)}")
        print("OK — trade excluido del recovery monitor. Gestionar manualmente el 19 abril.")
