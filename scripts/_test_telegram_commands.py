"""Test de todos los comandos Telegram — verifica que cada query/lógica funciona.

No requiere el bot corriendo. Ejecuta la lógica interna de cada handler
y reporta OK / ERROR con el output esperado.

Uso:
    python scripts/_test_telegram_commands.py
"""
import asyncio
import sys
sys.path.insert(0, '.')


async def test_status():
    """Replica lógica de /status."""
    from infrastructure.db.sqlite import get_last_n_trade_records
    from infrastructure.db.duckdb import get_sharpe_rolling, get_max_drawdown
    records = get_last_n_trade_records(20)
    resolved = [r for r in records if r["result"] is not None]
    pnl = sum(r["pnl_net"] for r in resolved if r["pnl_net"])
    open_positions = len([r for r in records if r["result"] is None])
    sharpe = get_sharpe_rolling(20)
    drawdown = get_max_drawdown(20)
    return {
        "pnl_ultimos_20": round(pnl, 4),
        "posiciones_abiertas": open_positions,
        "sharpe": round(sharpe, 4) if sharpe else None,
        "max_drawdown": round(drawdown, 4) if drawdown else None,
    }


async def test_positions():
    """Replica lógica de /positions — obtiene precio actual de cada posición."""
    from infrastructure.db.sqlite import get_db
    from infrastructure.market.polymarket import get_clob_price
    from phase2.position import compute_pnl
    from core.models.trade import Trade
    from core.enums import ExecutionStatus

    with get_db() as conn:
        rows = conn.execute("""
            SELECT t.trade_id, t.market_id, t.action, t.entry_price,
                   t.sizing_usdc, t.fees_paid, t.estimated_probability,
                   t.resolution_date
            FROM trades t
            LEFT JOIN trade_results r ON t.trade_id = r.trade_id
            WHERE t.status = 'EXECUTED' AND r.trade_id IS NULL
            ORDER BY t.timestamp_entry DESC
        """).fetchall()

    results = []
    for row in rows:
        trade = Trade(
            trade_id=row["trade_id"],
            cycle_id="",
            market_id=row["market_id"],
            action=row["action"],
            order_type="LIMIT_GTD",
            entry_price=row["entry_price"],
            sizing_usdc=row["sizing_usdc"],
            kelly_f=0.0,
            fees_paid=row["fees_paid"] or 0.0,
            status=ExecutionStatus.EXECUTED.value,
            estimated_probability=row["estimated_probability"],
        )
        try:
            book = await get_clob_price(trade.market_id)
            current = book.mid_price
            pnl = compute_pnl(trade, current)
            pct = (pnl / trade.sizing_usdc) * 100
            results.append({
                "trade_id": trade.trade_id[:8],
                "action": trade.action,
                "entry": trade.entry_price,
                "current": round(current, 4),
                "pnl": round(pnl, 4),
                "pct": round(pct, 1),
                "resolution_date": row["resolution_date"],
                "status": "OK",
            })
        except Exception as e:
            results.append({
                "trade_id": trade.trade_id[:8],
                "action": trade.action,
                "entry": trade.entry_price,
                "status": f"ERROR: {e}",
            })
    return results


async def test_report():
    """Replica lógica de /report."""
    from infrastructure.db.sqlite import get_db
    with get_db() as conn:
        row = conn.execute(
            "SELECT report_md, created_at FROM reflection_reports ORDER BY id DESC LIMIT 1"
        ).fetchone()
    if not row:
        return {"report": None, "msg": "Sin reportes de reflexión aún"}
    return {"created_at": row["created_at"], "chars": len(row["report_md"])}


async def test_config():
    """Replica lógica de /config."""
    from infrastructure.db.sqlite import get_config
    params = ["kelly", "max_exposure", "regime", "debate_rounds"]
    return {p: get_config(p, default="(default)") for p in params}


async def test_heuristics():
    """Replica lógica de /heuristics."""
    from infrastructure.db.vector import vector_store
    from infrastructure.llm.embeddings import embed_text
    try:
        store = vector_store()
        embedding = embed_text("trading prediction market")
        results = store.search("guideline_bank", embedding, top_k=10)
        return {"count": len(results), "items": [r.get("text", "")[:60] for r in results[:3]]}
    except Exception as e:
        return {"error": str(e)}


async def main():
    tests = [
        ("/status",      test_status),
        ("/positions",   test_positions),
        ("/report",      test_report),
        ("/config",      test_config),
        ("/heuristics",  test_heuristics),
    ]

    print("=" * 60)
    print("TEST COMANDOS TELEGRAM")
    print("=" * 60)

    all_ok = True
    for name, fn in tests:
        print(f"\n--- {name} ---")
        try:
            result = await fn()
            if isinstance(result, list):
                for item in result:
                    status = item.get("status", "OK")
                    tid = item.get("trade_id", "?")
                    action = item.get("action", "?")
                    entry = item.get("entry", 0)
                    current = item.get("current", "?")
                    pnl = item.get("pnl", "?")
                    pct = item.get("pct", "?")
                    res_date = item.get("resolution_date", "?")
                    if "ERROR" in str(status):
                        print(f"  [FAIL] {tid} {action} entry={entry} -> {status}")
                        all_ok = False
                    else:
                        print(f"  [OK]   {tid} {action} entry={entry:.3f} now={current} pnl={pnl:+.4f} ({pct:+.1f}%) res={str(res_date)[:10]}")
            else:
                print(f"  [OK]   {result}")
        except Exception as e:
            print(f"  [FAIL] EXCEPTION: {e}")
            all_ok = False

    print()
    print("=" * 60)
    print("RESULTADO FINAL:", "TODOS OK" if all_ok else "HAY ERRORES")
    print("=" * 60)

    # Comandos de control (no testeables sin bot corriendo)
    print("""
Comandos de control (requieren bot corriendo):
  /start   — arranca el pipeline
  /pause   — pausa entre ciclos (monitor sigue)
  /resume  — reanuda
  /sleep   — modo nocturno (no abre nuevas posiciones)
  /auto    — stop loss sin confirmación
  /manual  — stop loss pide confirmación (default)
  /kill    — kill switch total
""")


if __name__ == "__main__":
    asyncio.run(main())
