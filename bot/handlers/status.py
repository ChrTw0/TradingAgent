from __future__ import annotations

import asyncio
import logging

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from infrastructure.db.sqlite import get_last_n_trade_records, get_db
from infrastructure.db.duckdb import get_sharpe_rolling, get_max_drawdown
from infrastructure.market.polymarket import get_clob_price
from phase2.position import compute_pnl
from core.models.trade import Trade
from core.enums import ExecutionStatus

logger = logging.getLogger(__name__)
router = Router()


@router.message(Command("status"))
async def cmd_status(message: Message) -> None:
    """PnL día, posiciones abiertas, régimen actual, Brier Score."""
    try:
        records = get_last_n_trade_records(20)
        resolved = [r for r in records if r["result"] is not None]
        pnl = sum(r["pnl_net"] for r in resolved if r["pnl_net"])
        # Solo contar EXECUTED sin resultado — excluye ABORTEDs
        open_positions = len([r for r in records if r["result"] is None and r["status"] == "EXECUTED"])
        sharpe = get_sharpe_rolling(20)
        drawdown = get_max_drawdown(20)

        sharpe_str = f"{sharpe:.3f}" if sharpe is not None else "N/A"
        drawdown_str = f"{drawdown:.3f}" if drawdown is not None else "N/A"

        await message.answer(
            f"📊 *Status*\n"
            f"PnL (últimos 20): `{pnl:+.2f} USDC`\n"
            f"Posiciones abiertas: `{open_positions}`\n"
            f"Sharpe rolling: `{sharpe_str}`\n"
            f"Max drawdown: `{drawdown_str}`",
            parse_mode="Markdown",
        )
    except Exception as e:
        await message.answer(f"Error obteniendo status: {e}")


@router.message(Command("positions"))
async def cmd_positions(message: Message) -> None:
    """Lista posiciones abiertas con precio actual y PnL no realizado."""
    try:
        with get_db() as conn:
            rows = conn.execute("""
                SELECT t.trade_id, t.market_id, t.action, t.entry_price,
                       t.sizing_usdc, t.fees_paid, t.estimated_probability
                FROM trades t
                LEFT JOIN trade_results r ON t.trade_id = r.trade_id
                WHERE t.status = 'EXECUTED' AND r.trade_id IS NULL
                ORDER BY t.timestamp_entry DESC
            """).fetchall()

        if not rows:
            await message.answer("Sin posiciones abiertas.")
            return

        async def _fetch_one(row) -> str:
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
                arrow = "📈" if pnl >= 0 else "📉"
                return (
                    f"{arrow} *{trade.action}* entry=`{trade.entry_price:.4f}` "
                    f"now=`{current:.4f}` PnL=`{pnl:+.2f}` (`{pct:+.1f}%`) "
                    f"— `{trade.trade_id[:8]}`"
                )
            except Exception as e:
                return f"⚠️ *{trade.action}* entry=`{trade.entry_price:.4f}` — precio no disponible ({e})"

        results = await asyncio.gather(*[_fetch_one(r) for r in rows])
        lines = [f"*Posiciones abiertas ({len(rows)}):*\n"]
        for line in results:
            lines.append(line)

        await message.answer("\n".join(lines), parse_mode="Markdown")
    except Exception as e:
        await message.answer(f"Error: {e}")


@router.message(Command("report"))
async def cmd_report(message: Message) -> None:
    """Último reporte del Agente Reflexión."""
    from infrastructure.db.sqlite import get_db
    try:
        with get_db() as conn:
            row = conn.execute(
                "SELECT report_md, created_at FROM reflection_reports ORDER BY id DESC LIMIT 1"
            ).fetchone()
        if not row:
            await message.answer("Sin reportes de reflexión aún.")
            return
        await message.answer(f"🧠 *Último reporte ({row['created_at'][:10]})*\n\n{row['report_md'][:3000]}", parse_mode="Markdown")
    except Exception as e:
        await message.answer(f"Error: {e}")


@router.message(Command("heuristics"))
async def cmd_heuristics(message: Message) -> None:
    """Meta-guidelines activas con sus pesos."""
    from infrastructure.db.vector import vector_store
    from infrastructure.llm.embeddings import embed_text
    try:
        store = vector_store()
        results = store.search("guideline_bank", embed_text("trading prediction market"), top_k=10)
        if not results:
            await message.answer("Sin heurísticas activas.")
            return
        lines = ["*Heurísticas activas:*"]
        for r in sorted(results, key=lambda x: x.get("weight", 0), reverse=True):
            lines.append(f"• `[{r.get('weight', 0):.2f}]` {r.get('text', '')[:80]}")
        await message.answer("\n".join(lines), parse_mode="Markdown")
    except Exception as e:
        await message.answer(f"Error: {e}")
