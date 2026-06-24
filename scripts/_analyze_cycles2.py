"""Analisis profundo parte 2 — domain, dias al vencimiento, correlaciones, edge efectivo."""
import json
import os
import sqlite3
from datetime import datetime, timezone

DB = "C:/Users/Tekim/Desktop/TradingAgent/proyecto/data/tradingagent.db"
CYCLES_DIR = "C:/Users/Tekim/Desktop/TradingAgent/proyecto/output/cycles"

db = sqlite3.connect(DB)
db.row_factory = sqlite3.Row

trades = db.execute("""
    SELECT t.cycle_id, t.market_question, t.action, t.entry_price, t.sizing_usdc,
           t.timestamp_entry, t.domain, t.resolution_date,
           tr.result, tr.resolution_price, tr.pnl_net, tr.timestamp_resolution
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
        "domain": t["domain"] or "unknown",
        "ts_entry": t["timestamp_entry"],
        "ts_res": t["timestamp_resolution"],
        "resolution_date": t["resolution_date"],
    }
    # Dias al vencimiento en el momento de entrada
    try:
        if t["resolution_date"] and t["timestamp_entry"]:
            rd = datetime.fromisoformat(t["resolution_date"].replace("Z", "+00:00"))
            te = datetime.fromisoformat(t["timestamp_entry"].replace("Z", "+00:00"))
            if rd.tzinfo is None:
                rd = rd.replace(tzinfo=timezone.utc)
            if te.tzinfo is None:
                te = te.replace(tzinfo=timezone.utc)
            rec["days_to_res"] = max(0, (rd - te).total_seconds() / 86400)
        else:
            rec["days_to_res"] = None
    except Exception:
        rec["days_to_res"] = None

    if not os.path.exists(path):
        records.append(rec)
        continue
    with open(path, encoding="utf-8") as f:
        d = json.load(f)
    s = d["phase1"]["signal"]

    def parse(raw):
        if isinstance(raw, dict): return raw
        if isinstance(raw, str) and raw.strip():
            try: return json.loads(raw)
            except: return {}
        return {}

    da   = parse(d["phase1"].get("devil_critique", {}))
    bull = parse(d["phase1"].get("bull_argument", {}))
    bear = parse(d["phase1"].get("bear_argument", {}))

    rec.update({
        "est_prob":    s["estimated_probability"],
        "market_prob": s["market_probability"],
        "edge":        s["edge"],
        "confidence":  s["confidence"],
        "bull_prob":   bull.get("estimated_probability"),
        "bear_prob":   bear.get("estimated_probability"),
        "da_adj":      da.get("adjusted_probability"),
        "da_rec":      str(da.get("recommendation", "")),
        "da_risk":     str(da.get("consensus_risk", "")),
    })
    records.append(rec)

wins   = [r for r in records if r["result"] == "WIN"  and "edge" in r]
losses = [r for r in records if r["result"] == "LOSS" and "edge" in r]

def avg(lst): return sum(lst) / len(lst) if lst else 0
def pct(a, b): return f"{a/(a+b)*100:.0f}%" if (a+b) > 0 else "N/A"

# --- DOMAIN ANALYSIS ---
print("=== 1. WIN RATE BY DOMAIN ===")
domains = sorted(set(r["domain"] for r in records if "edge" in r))
for dom in domains:
    dw = [r for r in wins   if r["domain"] == dom]
    dl = [r for r in losses if r["domain"] == dom]
    total = len(dw) + len(dl)
    if total == 0: continue
    pnl = sum(r["pnl"] for r in dw + dl)
    print(f"  {dom:<12} n={total:>2}  WIN={len(dw)} LOSS={len(dl)}  "
          f"winrate={pct(len(dw),len(dl))}  total_pnl={pnl:+.2f}")
print()

# --- DIAS AL VENCIMIENTO ---
print("=== 2. WIN RATE BY DAYS TO RESOLUTION AT ENTRY ===")
buckets = [(0,7,"<7d"), (7,21,"7-21d"), (21,60,"21-60d"), (60,999,">60d")]
for lo, hi, label in buckets:
    bw = [r for r in wins   if r.get("days_to_res") is not None and lo <= r["days_to_res"] < hi]
    bl = [r for r in losses if r.get("days_to_res") is not None and lo <= r["days_to_res"] < hi]
    total = len(bw) + len(bl)
    if total == 0: continue
    pnl = sum(r["pnl"] for r in bw + bl)
    print(f"  {label:<8} n={total:>2}  WIN={len(bw)} LOSS={len(bl)}  "
          f"winrate={pct(len(bw),len(bl))}  total_pnl={pnl:+.2f}  "
          f"avg_edge_win={avg([r['edge'] for r in bw]):.3f}  "
          f"avg_edge_loss={avg([r['edge'] for r in bl]):.3f}")
print()

# --- EDGE EFECTIVO: edge - 2% fee ---
print("=== 3. EDGE EFECTIVO (edge - 0.02 fee) ===")
print("Distribucion de edge efectivo en WINS:")
for r in sorted(wins, key=lambda x: x["edge"], reverse=True):
    eff = r["edge"] - 0.02
    print(f"  {r['question'][:45]:<46} edge={r['edge']:.3f}  eff={eff:.3f}  pnl={r['pnl']:+.2f}")
print()
print("Distribucion de edge efectivo en LOSSES:")
for r in sorted(losses, key=lambda x: x["edge"], reverse=True):
    eff = r["edge"] - 0.02
    print(f"  {r['question'][:45]:<46} edge={r['edge']:.3f}  eff={eff:.3f}  pnl={r['pnl']:+.2f}")
print()

# --- KELLY EFECTIVO CON ERROR DE MODELO ±0.20 ---
print("=== 4. KELLY EFECTIVO CON ERROR DE MODELO +-0.20 ===")
print("Formula: f* = (b*p - q) / b  donde b=payout, p=est_prob, q=1-p")
print("Con error +-0.20 el rango de f* es [f*(p-0.20), f*(p+0.20)]")
print()
for r in sorted(wins + losses, key=lambda x: x["edge"], reverse=True)[:15]:
    p   = r["est_prob"]
    mkt = r["market_prob"]
    # payout b = (1 - mkt) / mkt si apostamos contra el mercado
    if r["action"] == "NO":
        b = mkt / (1 - mkt)   # apostamos NO: payout = precio_YES / precio_NO
    else:
        b = (1 - mkt) / mkt   # apostamos YES
    def kelly(p_est, b):
        q = 1 - p_est
        f = (b * p_est - q) / b
        return round(f, 3)
    f_mid  = kelly(p, b)
    f_low  = kelly(max(0.01, p - 0.20), b)
    f_high = kelly(min(0.99, p + 0.20), b)
    neg = "NEG" if f_low < 0 else "   "
    print(f"  {r['question'][:40]:<41} {r['result']:<5} "
          f"edge={r['edge']:.3f}  "
          f"f*=[{f_low:.2f},{f_mid:.2f},{f_high:.2f}] {neg}")
print()

# --- CORRELACION YES/NO CON DOMAIN ---
print("=== 5. YES vs NO POR DOMAIN ===")
for dom in domains:
    dw_yes = [r for r in wins   if r["domain"]==dom and r["action"]=="YES"]
    dw_no  = [r for r in wins   if r["domain"]==dom and r["action"]=="NO"]
    dl_yes = [r for r in losses if r["domain"]==dom and r["action"]=="YES"]
    dl_no  = [r for r in losses if r["domain"]==dom and r["action"]=="NO"]
    total = len(dw_yes)+len(dw_no)+len(dl_yes)+len(dl_no)
    if total == 0: continue
    print(f"  {dom:<12}  YES: WIN={len(dw_yes)} LOSS={len(dl_yes)}  "
          f"NO: WIN={len(dw_no)} LOSS={len(dl_no)}")
print()

# --- CONFIANZA CALIBRADA: est_prob vs resolution_price ---
print("=== 6. CALIBRACION: EST_PROB vs RESOLUTION_PRICE ===")
calibrated = [(r["est_prob"], r["resolution_price"], r["result"], r["question"][:40])
              for r in records if "est_prob" in r and r.get("resolution_price") is not None]
errors = [abs(e - rp) for e, rp, _, _ in calibrated]
print(f"  n={len(calibrated)}  avg_abs_error={avg(errors):.3f}  "
      f"max_error={max(errors):.3f}  min_error={min(errors):.3f}")
# Brier score
brier = avg([(e - rp)**2 for e, rp, _, _ in calibrated])
print(f"  Brier score (est_prob vs resolution): {brier:.4f}")
print(f"  (Polymarket benchmark: 0.187 | Expert superforecasters: ~0.02-0.12)")
print()
print("  Largest calibration errors:")
for e, rp, res, q in sorted(calibrated, key=lambda x: abs(x[0]-x[1]), reverse=True)[:8]:
    print(f"    est={e:.2f} res={rp:.2f} err={abs(e-rp):.2f} {res:<5} {q}")
print()

# --- DA DELTA COMO PREDICTOR BINARIO ---
print("=== 7. DA DELTA COMO PREDICTOR (threshold analysis) ===")
with_da = [r for r in records if "edge" in r and r.get("da_adj") is not None
           and r["result"] in ("WIN","LOSS")]
for threshold in [0.00, 0.02, 0.05, 0.10, 0.15, 0.20]:
    aligned = [r for r in with_da if abs(r["est_prob"] - r["da_adj"]) <= threshold]
    misalign = [r for r in with_da if abs(r["est_prob"] - r["da_adj"]) > threshold]
    aw = sum(1 for r in aligned  if r["result"]=="WIN")
    al = sum(1 for r in aligned  if r["result"]=="LOSS")
    mw = sum(1 for r in misalign if r["result"]=="WIN")
    ml = sum(1 for r in misalign if r["result"]=="LOSS")
    print(f"  DA_delta <= {threshold:.2f}: n={len(aligned):>2}  "
          f"winrate={pct(aw,al)}  pnl={sum(r['pnl'] for r in aligned):+.2f}  ||  "
          f"DA_delta > {threshold:.2f}: n={len(misalign):>2}  "
          f"winrate={pct(mw,ml)}  pnl={sum(r['pnl'] for r in misalign):+.2f}")
print()

# --- EDGE THRESHOLD SWEEP ---
print("=== 8. EDGE THRESHOLD SWEEP (retroactivo) ===")
with_edge = [r for r in records if "edge" in r and r["result"] in ("WIN","LOSS")]
for thresh in [0.05, 0.08, 0.10, 0.12, 0.15, 0.18, 0.20]:
    trade  = [r for r in with_edge if abs(r["edge"]) >= thresh]
    skip   = [r for r in with_edge if abs(r["edge"]) <  thresh]
    tw = sum(1 for r in trade if r["result"]=="WIN")
    tl = sum(1 for r in trade if r["result"]=="LOSS")
    sw = sum(1 for r in skip  if r["result"]=="WIN")
    sl = sum(1 for r in skip  if r["result"]=="LOSS")
    t_pnl = sum(r["pnl"] for r in trade)
    s_pnl = sum(r["pnl"] for r in skip)
    print(f"  thresh={thresh:.2f}  TRADE n={len(trade):>2} "
          f"wr={pct(tw,tl)} pnl={t_pnl:+.2f}  |  "
          f"SKIP n={len(skip):>2} wr={pct(sw,sl)} pnl={s_pnl:+.2f}")
