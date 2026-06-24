"""Corrige el trade de Viking FK (30d92341).

Situacion:
- DB tiene result=WIN pnl=+0.84 desde 2026-04-07 (venta registrada en DB)
- Pero Polymarket muestra la posicion AUN ABIERTA (venta fallo on-chain silenciosamente)
- Ademas market_question esta vacio

Fix:
1. Eliminar el result falso de trade_results
2. Actualizar market_question para que recovery monitor pueda re-analizar
"""
import sys
sys.path.insert(0, '.')
from infrastructure.db.sqlite import get_db

TRADE_ID = "30d92341e8fdb5685b7b1d0240a77a01982da32aa030d9dfe77dea8ef450ed40"
QUESTION = "Will Viking FK win on 2026-04-18?"

def main():
    with get_db() as conn:
        # Verificar estado actual
        t = conn.execute("SELECT trade_id, action, entry_price, market_question FROM trades WHERE trade_id=?", (TRADE_ID,)).fetchone()
        r = conn.execute("SELECT result, pnl_net, timestamp_resolution FROM trade_results WHERE trade_id=?", (TRADE_ID,)).fetchone()
        print(f"Trade: {dict(t)}")
        print(f"Result actual: {dict(r) if r else None}")

        # Eliminar result falso
        conn.execute("DELETE FROM trade_results WHERE trade_id=?", (TRADE_ID,))
        print(f"\nResult eliminado.")

        # Actualizar market_question
        conn.execute("UPDATE trades SET market_question=? WHERE trade_id=?", (QUESTION, TRADE_ID))
        print(f"market_question actualizado: '{QUESTION}'")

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
