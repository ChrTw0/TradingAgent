"""Análisis cuantitativo profundo de WIN vs LOSS cycles."""
import json
import os
import sqlite3

DB = "C:/Users/Tekim/Desktop/TradingAgent/proyecto/data/tradingagent.db"
CYCLES_DIR = "C:/Users/Tekim/Desktop/TradingAgent/proyecto/output/cycles"

db = sqlite3.connect(DB)
db.row_factory = sqlite3.Row

trades = db.execute("""
    SELECT t.cycle_id, t.market_question, t.action, t.entry_price, t.sizing_usdc,
           t.timestamp_entry, t.domain, tr.result, tr.resolution_price, tr.pnl_net,
           tr.timestamp_resolution
    FROM trades t
    JOIN trade_results tr ON t.trade_id = tr.trade_id
    WHERE t.cycle_id NOT LIKE 'ORPHAN%'
    ORDER BY t.timestamp_entry
""").fetchall()

records = []
for t in trades:
    cycle = t["cycle_id"]
    path = f"{CYCLES_DIR}/{cycle}.json"
    rec = {
        "cycle": cycle,
        "question": t["market_question"] or "?",
        "action": t["action"],
        "entry": t["entry_price"],
        "result": t["result"],
        "pnl": t["pnl_net"],
        "resolution_price": t["resolution_price"],
        "domain": t["domain"],
        "ts_entry": t["timestamp_entry"],
        "ts_res": t["timestamp_resolution"],
    }
    if not os.path.exists(path):
        records.append(rec)
        continue
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    s = d["phase1"]["signal"]

    def parse(raw):
        if isinstance(raw, dict):
            return raw
        if isinstance(raw, str) and raw.strip():
            try:
                return json.loads(raw)
            except Exception:
                return {}
        return {}

    da   = parse(d["phase1"].get("devil_critique", {}))
    bull = parse(d["phase1"].get("bull_argument", {}))
    bear = parse(d["phase1"].get("bear_argument", {}))

    rec.update({
        "est_prob":   s["estimated_probability"],
        "market_prob": s["market_probability"],
        "edge":       s["edge"],
        "confidence": s["confidence"],
        "reasoning":  s["reasoning"],
        "bull_prob":  bull.get("estimated_probability"),
        "bear_prob":  bear.get("estimated_probability"),
        "bull_conf":  bull.get("confidence"),
        "bear_conf":  bear.get("confidence"),
        "da_adj":     da.get("adjusted_probability"),
        "da_conf":    da.get("adjusted_confidence"),
        "da_rec":     str(da.get("recommendation", "")),
        "da_risk":    str(da.get("consensus_risk", "")),
        "hallucination_flags": da.get("hallucination_flags", []),
        "invalidated": da.get("invalidated_premises", []),
    })
    records.append(rec)

wins   = [r for r in records if r["result"] == "WIN"  and "edge" in r]
losses = [r for r in records if r["result"] == "LOSS" and "edge" in r]

def avg(lst): return sum(lst) / len(lst) if lst else 0

print(f"Total con cycle data: {len(records)} | WINS={len(wins)} | LOSSES={len(losses)}")
print()

# --- DIMENSION 1: Edge ---
print("=== 1. EDGE DISTRIBUTION ===")
print(f"WIN   avg={avg([r['edge'] for r in wins]):.3f}  "
      f"min={min(r['edge'] for r in wins):.3f}  "
      f"max={max(r['edge'] for r in wins):.3f}")
print(f"LOSS  avg={avg([r['edge'] for r in losses]):.3f}  "
      f"min={min(r['edge'] for r in losses):.3f}  "
      f"max={max(r['edge'] for r in losses):.3f}")
print()

# --- DIMENSION 2: Confidence ---
print("=== 2. CONFIDENCE ===")
print(f"WIN   avg={avg([r['confidence'] for r in wins]):.3f}")
print(f"LOSS  avg={avg([r['confidence'] for r in losses]):.3f}")
print()

# --- DIMENSION 3: Direction YES/NO ---
win_no  = [r for r in wins   if r["action"] == "NO"]
win_yes = [r for r in wins   if r["action"] == "YES"]
loss_no  = [r for r in losses if r["action"] == "NO"]
loss_yes = [r for r in losses if r["action"] == "YES"]
total_no  = len(win_no)  + len(loss_no)
total_yes = len(win_yes) + len(loss_yes)
print("=== 3. ACTION DIRECTION ===")
print(f"NO trades:  WIN={len(win_no)} LOSS={len(loss_no)} "
      f"winrate={len(win_no)/total_no*100:.0f}%  "
      f"avg_pnl_win={avg([r['pnl'] for r in win_no]):.2f}  "
      f"avg_pnl_loss={avg([r['pnl'] for r in loss_no]):.2f}")
print(f"YES trades: WIN={len(win_yes)} LOSS={len(loss_yes)} "
      f"winrate={len(win_yes)/total_yes*100:.0f}%  "
      f"avg_pnl_win={avg([r['pnl'] for r in win_yes]):.2f}  "
      f"avg_pnl_loss={avg([r['pnl'] for r in loss_yes]):.2f}")
print()

# --- DIMENSION 4: Trader-DA delta ---
wins_da   = [r for r in wins   if r.get("da_adj") is not None]
losses_da = [r for r in losses if r.get("da_adj") is not None]
print("=== 4. TRADER-DA ALIGNMENT ===")
if wins_da:
    deltas = [abs(r["est_prob"] - r["da_adj"]) for r in wins_da]
    print(f"WIN   n={len(wins_da)}  avg_delta={avg(deltas):.3f}  "
          f"delta=0 count={sum(1 for d in deltas if d < 0.01)}")
if losses_da:
    deltas = [abs(r["est_prob"] - r["da_adj"]) for r in losses_da]
    print(f"LOSS  n={len(losses_da)}  avg_delta={avg(deltas):.3f}  "
          f"delta=0 count={sum(1 for d in deltas if d < 0.01)}")
print()

# --- DIMENSION 5: Bull-Bear spread ---
wins_bb   = [r for r in wins   if r.get("bull_prob") and r.get("bear_prob")]
losses_bb = [r for r in losses if r.get("bull_prob") and r.get("bear_prob")]
print("=== 5. BULL-BEAR SPREAD ===")
if wins_bb:
    spreads = [abs(r["bull_prob"] - r["bear_prob"]) for r in wins_bb]
    print(f"WIN   n={len(wins_bb)}  avg_spread={avg(spreads):.3f}  "
          f"min={min(spreads):.3f}  max={max(spreads):.3f}")
if losses_bb:
    spreads = [abs(r["bull_prob"] - r["bear_prob"]) for r in losses_bb]
    print(f"LOSS  n={len(losses_bb)}  avg_spread={avg(spreads):.3f}  "
          f"min={min(spreads):.3f}  max={max(spreads):.3f}")
print()

# --- DIMENSION 6: Entry price buckets ---
print("=== 6. ENTRY PRICE BUCKETS ===")
for label, group in [("WIN", wins), ("LOSS", losses)]:
    low  = [r for r in group if r["entry"] < 0.30]
    mid  = [r for r in group if 0.30 <= r["entry"] < 0.55]
    high = [r for r in group if r["entry"] >= 0.55]
    print(f"{label}  <30c={len(low)}({len(low)/len(group)*100:.0f}%) "
          f"30-55c={len(mid)}({len(mid)/len(group)*100:.0f}%) "
          f">55c={len(high)}({len(high)/len(group)*100:.0f}%)")
print()

# --- DIMENSION 7: DA recommendation keywords ---
print("=== 7. DA RECOMMENDATION KEYWORDS ===")
for kw in ["Avoid", "Watch", "Monitor", "Ignore"]:
    w = sum(1 for r in wins_da   if kw in r.get("da_rec", ""))
    l = sum(1 for r in losses_da if kw in r.get("da_rec", ""))
    print(f'  DA says "{kw}" -> WIN={w} LOSS={l}')
print()

# --- DIMENSION 8: DA structural conflict (DA adj < market, trader > market) ---
print("=== 8. STRUCTURAL CONFLICT (DA vs TRADER vs MARKET) ===")
conflict_wins   = [r for r in wins_da   if r["da_adj"] < r["market_prob"] and r["est_prob"] > r["market_prob"]]
conflict_losses = [r for r in losses_da if r["da_adj"] < r["market_prob"] and r["est_prob"] > r["market_prob"]]
aligned_wins    = [r for r in wins_da   if not (r["da_adj"] < r["market_prob"] and r["est_prob"] > r["market_prob"])]
aligned_losses  = [r for r in losses_da if not (r["da_adj"] < r["market_prob"] and r["est_prob"] > r["market_prob"])]
print(f"Conflict (DA<mkt, Trader>mkt): WIN={len(conflict_wins)} LOSS={len(conflict_losses)}")
print(f"Aligned (no conflict):         WIN={len(aligned_wins)}  LOSS={len(aligned_losses)}")
print()

# --- DIMENSION 9: Edge > 0.12 filter retroactive ---
print("=== 9. RETROACTIVE MIN_EDGE=0.12 FILTER ===")
would_trade   = [r for r in records if "edge" in r and abs(r["edge"]) >= 0.12]
would_skip    = [r for r in records if "edge" in r and abs(r["edge"]) < 0.12]
wt_wins  = [r for r in would_trade if r["result"] == "WIN"]
wt_losses= [r for r in would_trade if r["result"] == "LOSS"]
ws_wins  = [r for r in would_skip  if r["result"] == "WIN"]
ws_losses= [r for r in would_skip  if r["result"] == "LOSS"]
print(f"Would TRADE (edge>=0.12): n={len(would_trade)}  "
      f"WIN={len(wt_wins)} LOSS={len(wt_losses)}  "
      f"winrate={len(wt_wins)/len(would_trade)*100:.0f}%  "
      f"total_pnl={sum(r['pnl'] for r in would_trade):.2f}")
print(f"Would SKIP  (edge<0.12):  n={len(would_skip)}   "
      f"WIN={len(ws_wins)} LOSS={len(ws_losses)}  "
      f"winrate={len(ws_wins)/len(would_skip)*100:.0f}%  "
      f"total_pnl={sum(r['pnl'] for r in would_skip):.2f}")
print()

# --- DIMENSION 10: Full sorted table ---
print("=== 10. ALL TRADES SORTED BY EDGE ===")
print(f"{'Q':<52} {'ACT':<4} {'RES':<5} {'ENTRY':<6} {'EDGE':<6} {'CONF':<5} {'DA':<5} {'BB':<5} {'PNL'}")
for r in sorted([r for r in records if "edge" in r], key=lambda x: x["edge"], reverse=True):
    bb  = round(abs(r["bull_prob"] - r["bear_prob"]), 2) if r.get("bull_prob") and r.get("bear_prob") else "-"
    da  = round(r["da_adj"], 2) if r.get("da_adj") is not None else "-"
    print(f"{r['question'][:51]:<52} {r['action']:<4} {r['result']:<5} "
          f"{r['entry']:<6.2f} {r['edge']:<6.3f} {r['confidence']:<5.2f} "
          f"{str(da):<5} {str(bb):<5} {r['pnl']:.2f}")
