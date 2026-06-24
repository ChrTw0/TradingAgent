"""Limpieza completa: resetea cola + elimina trades ABORTED de hoy."""
import sys
sys.path.insert(0, '.')
from infrastructure.db.sqlite import get_db

with get_db() as conn:
    # 1. Resetear cola completa
    n_queue = conn.execute("DELETE FROM candidate_queue").rowcount
    print(f"Cola limpiada: {n_queue} candidatos eliminados")

    # 2. Eliminar trades ABORTED de hoy
    n_trades = conn.execute("""
        DELETE FROM trades
        WHERE status = 'ABORTED'
          AND date(timestamp_entry) = date('now')
    """).rowcount
    print(f"Trades ABORTED hoy eliminados: {n_trades}")

    conn.commit()

    # Verificación final
    executed = conn.execute("SELECT COUNT(*) as n FROM trades WHERE status = 'EXECUTED'").fetchone()
    print(f"Trades EXECUTED activos: {executed['n']}")
