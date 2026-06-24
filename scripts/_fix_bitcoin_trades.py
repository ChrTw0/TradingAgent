"""Corrige la posicion de Bitcoin YES en DB.

Polymarket consolida ambas compras en una sola posicion de 10.5 acciones.
El trade antiguo (7af9ad53, 2026-04-10) es parte de esa posicion consolidada.
Dejamos solo el trade reciente (a78027f1) con los datos reales de Polymarket:
  - 10.5 acciones @ avg 27c = $2.84 sizing
"""
import sys
sys.path.insert(0, '.')
from infrastructure.db.sqlite import get_db

TRADE_OLD  = "7af9ad53045075627d434cc62a2bd5c882579d390d4716503f1478875b25882e"
TRADE_KEEP = "a78027f14b9cb9529aa29282857d549de72969cea7d4b56341917704d1ea5ae1"

def main():
    with get_db() as conn:
        # Mostrar estado actual
        rows = conn.execute(
            "SELECT trade_id, sizing_usdc, entry_price FROM trades WHERE trade_id IN (?, ?)",
            (TRADE_OLD, TRADE_KEEP)
        ).fetchall()
        print("Trades Bitcoin actuales:")
        for r in rows:
            print(f"  {r['trade_id'][:8]} entry={r['entry_price']} sizing={r['sizing_usdc']}")

        # Actualizar el trade que se mantiene con los datos reales de Polymarket
        conn.execute("""
            UPDATE trades
            SET sizing_usdc = 2.84,
                entry_price = 0.27
            WHERE trade_id = ?
        """, (TRADE_KEEP,))
        print(f"\nActualizado {TRADE_KEEP[:8]}: sizing=2.84, entry=0.27")

        # Eliminar el trade antiguo
        conn.execute("DELETE FROM trades WHERE trade_id = ?", (TRADE_OLD,))
        print(f"Eliminado: {TRADE_OLD[:8]}")

    print()
    print("Posiciones abiertas finales:")
    with get_db() as conn:
        rows = conn.execute("""
            SELECT t.trade_id, t.action, t.entry_price, t.sizing_usdc, t.market_question
            FROM trades t
            LEFT JOIN trade_results r ON t.trade_id = r.trade_id
            WHERE t.status = 'EXECUTED' AND r.trade_id IS NULL
            ORDER BY t.timestamp_entry DESC
        """).fetchall()
        for r in rows:
            print(f"  {r['trade_id'][:8]} {r['action']} {r['entry_price']} sizing={r['sizing_usdc']} '{r['market_question'][:50]}'")

if __name__ == "__main__":
    main()
