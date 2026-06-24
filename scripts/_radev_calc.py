import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from infrastructure.db.sqlite import get_db

CURRENT_PRICE_NO = 0.175  # precio actual de Radev NO token en el mercado
STOP_LOSS_PCT = 0.40

with get_db() as conn:
    row = conn.execute("""
        SELECT trade_id, market_id, action, entry_price, sizing_usdc, kelly_f,
               estimated_probability, resolution_date
        FROM trades
        WHERE entry_price BETWEEN 0.38 AND 0.42
          AND action = 'NO'
        ORDER BY timestamp_entry DESC
        LIMIT 1
    """).fetchone()
    if not row:
        print("No encontrado — buscando todos los trades:")
        rows = conn.execute("SELECT trade_id, action, entry_price, sizing_usdc, status FROM trades WHERE status='OPEN'").fetchall()
        for r in rows:
            print(dict(r))
    else:
        t = dict(row)
        print("=== TRADE RADEV NO ===")
        print(t)

        entry = t['entry_price']       # 0.40 (precio del NO token al entrar)
        sizing = t['sizing_usdc']      # USDC invertidos
        est_prob = t['estimated_probability']

        # contratos = sizing / entry_price_no
        contracts = sizing / entry
        print(f"\nContratos estimados: {contracts:.1f}")

        # Valor actual de la posición
        current_value = contracts * CURRENT_PRICE_NO
        pnl = current_value - sizing
        pnl_pct = pnl / sizing * 100

        print(f"\n--- PnL actual ---")
        print(f"Entry price NO:   {entry:.2f}")
        print(f"Precio actual NO: {CURRENT_PRICE_NO:.3f}")
        print(f"Sizing USDC:      ${sizing:.2f}")
        print(f"Contratos:        {contracts:.1f}")
        print(f"Valor actual:     ${current_value:.2f}")
        print(f"PnL:              ${pnl:.2f} ({pnl_pct:.1f}%)")

        # Stop loss check
        stop_threshold = -sizing * STOP_LOSS_PCT
        print(f"\n--- Stop Loss ---")
        print(f"Threshold (-{STOP_LOSS_PCT*100:.0f}%): ${stop_threshold:.2f}")
        print(f"PnL actual:       ${pnl:.2f}")
        print(f"Stop loss activo: {'YES — dispararía' if pnl <= stop_threshold else 'NO — no dispara'}")

        # Si se resuelve NO (Radev NO es PM) → ganamos
        pnl_if_win = (contracts * 1.0) - sizing
        # Si se resuelve YES (Radev SÍ es PM) → perdemos todo
        pnl_if_lose = -sizing

        print(f"\n--- Escenarios resolución ---")
        print(f"Si Radev NO es PM (token NO → $1): PnL = ${pnl_if_win:.2f}")
        print(f"Si Radev SÍ es PM (token NO → $0): PnL = ${pnl_if_lose:.2f}")
        print(f"Valor esperado (mercado 82% YES): ${0.82 * pnl_if_lose + 0.18 * pnl_if_win:.2f}")
        print(f"Valor esperado (si real 50/50):   ${0.50 * pnl_if_lose + 0.50 * pnl_if_win:.2f}")
