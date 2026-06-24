"""Registra los 2 trades orphan de AITC y DMK.

Ambos ejecutaron on-chain el 2026-04-10 pero fallaron con :market_question bug.

AITC:
  - Cycle start: 2026-04-10 20:44:49
  - Order placed: market=106042778... price=0.43 size=6.98 GTD
  - Cycle failed: 20:53:10 :market_question
  - Polymarket: Will AITC win most seats West Bengal? NO 43c, 7.0 acciones, -$3.00, 2d hace

DMK:
  - Cycle start: 2026-04-10 20:55:43
  - Order placed: market=29327344... (condition_id bug — mismo mercado Bitcoin token)
    PERO Polymarket muestra DMK NO 27c 11.1 acciones -$3.00 2d hace
    El market_id real de DMK segun phase1 enricher: 107924694...
  - Nota: el log muestra que el bot analizo DMK (107924694) pero coloco orden en 29327344
    Sin embargo Polymarket confirma la compra como DMK NO 27c
    Usamos el market_id del token comprado (29327344) como condition_id
    y el market_id de DMK (107924694) como market_id logico
"""
import sys, hashlib, json
from datetime import datetime, timezone
sys.path.insert(0, '.')
from infrastructure.db.sqlite import get_db

def fake_trade_id(market_id, action, prob, sizing, ts_iso):
    payload = {
        "market_id": market_id,
        "action": action,
        "estimated_probability": round(prob, 6),
        "sizing_usdc": round(sizing, 4),
        "timestamp": ts_iso,
    }
    return hashlib.sha256(json.dumps(payload, sort_keys=True).encode()).hexdigest()

TRADES = [
    {
        # AITC: order placed market=106042778... price=0.43 size=6.98
        # Polymarket: NO 43c, 7.0 acciones, -$3.00
        "trade_id":    fake_trade_id(
            "92772662362278961564503892441528169295723683486682937846804974953615046185185",
            "NO", 0.57, 3.0, "2026-04-10T20:52:38+00:00"
        ),
        "cycle_id":    "ORPHAN_RECOVERED",
        "market_id":   "92772662362278961564503892441528169295723683486682937846804974953615046185185",
        "condition_id": "106042778569020456846448290057936385726097394899443862594454878965392595546558",
        "action":      "NO",
        "order_type":  "LIMIT_GTD",
        "entry_price": 0.43,
        "sizing_usdc": round(6.98 * 0.43, 4),   # 3.0014
        "kelly_f":     0.0,
        "fees_paid":   0.02,
        "status":      "EXECUTED",
        "abort_reason": None,
        "shock_guard": 0,
        "estimated_probability": 0.57,
        "domain":      "Politics",
        "resolution_date": "2026-05-31T00:00:00+00:00",
        "market_question": "Will the All India Trinamool Congress (AITC) win the most seats in the 2026 West Bengal Legislative Assembly election?",
        "timestamp_entry": "2026-04-10T20:52:38+00:00",
    },
    {
        # DMK: Polymarket muestra NO 27c, 11.1 acciones, -$3.00, 2d hace
        # El bot compro via market 29327344 (condition_id Bitcoin token)
        # pero el mercado logico es DMK (107924694...)
        "trade_id":    fake_trade_id(
            "107924694893735497116945318285559920908299603917653035792594877502354802080747",
            "NO", 0.73, 3.0, "2026-04-10T20:58:48+00:00"
        ),
        "cycle_id":    "ORPHAN_RECOVERED",
        "market_id":   "107924694893735497116945318285559920908299603917653035792594877502354802080747",
        "condition_id": "29327344424049784079916606774851458363914714876732921112275621725959000161876",
        "action":      "NO",
        "order_type":  "LIMIT_GTD",
        "entry_price": 0.27,
        "sizing_usdc": round(11.11 * 0.27, 4),   # 2.9997
        "kelly_f":     0.0,
        "fees_paid":   0.02,
        "status":      "EXECUTED",
        "abort_reason": None,
        "shock_guard": 0,
        "estimated_probability": 0.73,
        "domain":      "Politics",
        "resolution_date": "2026-05-31T00:00:00+00:00",
        "market_question": "Will the Dravida Munnetra Kazhagam (DMK) win the most seats in the 2026 Tamil Nadu Legislative Assembly election?",
        "timestamp_entry": "2026-04-10T20:58:48+00:00",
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
            print(f"OK: {t['trade_id'][:8]} {t['action']} '{t['market_question'][:55]}'")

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
