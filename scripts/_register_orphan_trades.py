"""Registra los 3 trades huérfanos que fallaron por bug market_question en ledger.py.

Los trades se ejecutaron on-chain pero record_trade() falló antes de insertar en DB.
Datos reconstruidos desde output/pipeline.log y pantalla de Polymarket.
"""
import sys
sys.path.insert(0, '.')
from infrastructure.db.sqlite import get_db

TRADES = [
    {
        # 2026-04-10 20:59 | BUY 0.27 x11.11 | market 29327344...
        # Telegram: Bitcoin YES 28c, 10.5 acciones, -$3.00 (cycle anterior al de hoy)
        "trade_id":    "7af9ad53045075627d434cc62a2bd5c882579d390d4716503f1478875b25882e",
        "cycle_id":    "ORPHAN_RECOVERED",
        "market_id":   "29327344424049784079916606774851458363914714876732921112275621725959000161876",
        "condition_id": "29327344424049784079916606774851458363914714876732921112275621725959000161876",
        "action":      "YES",
        "order_type":  "LIMIT_GTD",
        "entry_price": 0.27,
        "sizing_usdc": round(11.11 * 0.27, 4),
        "kelly_f":     0.0,
        "fees_paid":   0.02,
        "status":      "EXECUTED",
        "abort_reason": None,
        "shock_guard": 0,
        "estimated_probability": None,
        "domain":      "Crypto",
        "resolution_date": "2026-04-30T00:00:00+00:00",
        "market_question": "Will Bitcoin reach $80,000 in April?",
        "timestamp_entry": "2026-04-10T20:59:10+00:00",
    },
    {
        # 2026-04-11 19:57 | BUY 0.27 x11.11 | market 22893138...
        # Telegram: Bitcoin YES 28c, 10.5 acciones, -$3.00
        "trade_id":    "a78027f14b9cb9529aa29282857d549de72969cea7d4b56341917704d1ea5ae1",
        "cycle_id":    "ORPHAN_RECOVERED",
        "market_id":   "22893138393795740138249503228269517733051888602506683062209713465144747482167",
        "condition_id": "22893138393795740138249503228269517733051888602506683062209713465144747482167",
        "action":      "YES",
        "order_type":  "LIMIT_GTD",
        "entry_price": 0.27,
        "sizing_usdc": round(11.11 * 0.27, 4),
        "kelly_f":     0.0,
        "fees_paid":   0.02,
        "status":      "EXECUTED",
        "abort_reason": None,
        "shock_guard": 0,
        "estimated_probability": None,
        "domain":      "Crypto",
        "resolution_date": "2026-04-30T00:00:00+00:00",
        "market_question": "Will Bitcoin reach $80,000 in April?",
        "timestamp_entry": "2026-04-11T19:57:05+00:00",
    },
    {
        # 2026-04-11 20:03 | BUY 0.63 x4.76 | market 71038587... (NO token de Natural Gas)
        # Telegram: Natural Gas NO 64c, 4.7 acciones, -$3.00
        "trade_id":    "f664a5c15f49ea3bb5e2f2d26b9eea30a631bc7f45254909c9edfc37cbbbcc37",
        "cycle_id":    "53acaf5a-ce4b-4c51-92f4-86c0f584fdba",
        "market_id":   "71038587424109496521673027306102812367697613292316069179180193806339544319278",
        "condition_id": "66330711353768770938811282413882446993744473825666051494239724776523287404933",
        "action":      "NO",
        "order_type":  "LIMIT_GTD",
        "entry_price": 0.63,
        "sizing_usdc": round(4.76 * 0.63, 4),
        "kelly_f":     0.45,
        "fees_paid":   0.02,
        "status":      "EXECUTED",
        "abort_reason": None,
        "shock_guard": 0,
        "estimated_probability": None,
        "domain":      "Finance",
        "resolution_date": "2026-04-30T00:00:00+00:00",
        "market_question": "Will Natural Gas (NG) hit (HIGH) $3.00 in April?",
        "timestamp_entry": "2026-04-11T20:03:10+00:00",
    },
]

def main():
    with get_db() as conn:
        for t in TRADES:
            existing = conn.execute(
                "SELECT trade_id FROM trades WHERE trade_id = ?", (t["trade_id"],)
            ).fetchone()
            if existing:
                print(f"Ya existe: {t['trade_id'][:8]}")
                continue

            conn.execute("""
                INSERT INTO trades (
                    trade_id, cycle_id, market_id, condition_id, action, order_type,
                    entry_price, sizing_usdc, kelly_f, fees_paid, status,
                    abort_reason, shock_guard, estimated_probability,
                    domain, resolution_date, market_question, timestamp_entry
                ) VALUES (
                    :trade_id, :cycle_id, :market_id, :condition_id, :action, :order_type,
                    :entry_price, :sizing_usdc, :kelly_f, :fees_paid, :status,
                    :abort_reason, :shock_guard, :estimated_probability,
                    :domain, :resolution_date, :market_question, :timestamp_entry
                )
            """, t)
            print(f"OK: {t['trade_id'][:8]} {t['action']} '{t['market_question']}'")

    print()
    print("Verificando posiciones abiertas finales:")
    with get_db() as conn:
        rows = conn.execute("""
            SELECT t.trade_id, t.action, t.entry_price, t.sizing_usdc, t.market_question
            FROM trades t
            LEFT JOIN trade_results r ON t.trade_id = r.trade_id
            WHERE t.status = 'EXECUTED' AND r.trade_id IS NULL
            ORDER BY t.timestamp_entry DESC
        """).fetchall()
        for r in rows:
            print(f"  {r['trade_id'][:8]} {r['action']} {r['entry_price']} '{r['market_question'][:50]}'")

if __name__ == "__main__":
    main()
