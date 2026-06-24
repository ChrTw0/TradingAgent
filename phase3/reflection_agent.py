from __future__ import annotations

import logging
from datetime import datetime

from config.settings import settings
from config.constants import REFLECTION_TRIGGER
from core.models.regime import RegimeMultipliers
from infrastructure.db.sqlite import get_last_n_trade_records, insert_reflection_report
from infrastructure.llm.client import chat_reflection
from phase3.calibration import compute_calibration_histogram, compute_portfolio_metrics
from phase3.memory.guideline_bank import add_guideline
from utils.prompt_loader import load_prompt

logger = logging.getLogger(__name__)


async def run_reflection(multipliers: RegimeMultipliers) -> str | None:
    """Ejecuta el Agente Reflexión (El Filósofo) cada REFLECTION_TRIGGER trades.

    Analiza los últimos N trades, identifica patrones de error,
    propone nuevas heurísticas y detecta concept drift.

    Args:
        multipliers: Multiplicadores Kelly actuales para contexto.

    Returns:
        Reporte en markdown si se ejecutó, None si no hay suficientes trades.
    """
    records = get_last_n_trade_records(REFLECTION_TRIGGER)

    if len(records) < REFLECTION_TRIGGER:
        logger.debug("Reflection skipped: only %d/%d trades resolved", len(records), REFLECTION_TRIGGER)
        return None

    histogram = compute_calibration_histogram()
    metrics = compute_portfolio_metrics()

    calibration_summary = _build_calibration_summary(histogram)
    trades_summary = _build_trades_summary(records)

    system_prompt = load_prompt("phase3", "reflection_agent", variables={
        "trades_window": str(REFLECTION_TRIGGER),
        "brier_rolling": str(round(metrics.avg_brier_score or 0, 4)),
        "sharpe_rolling": str(round(metrics.sharpe_ratio or 0, 3)),
        "win_rate": str(round((metrics.win_rate or 0) * 100, 1)),
        "max_drawdown": str(round(metrics.max_drawdown or 0, 3)),
        "kelly_bull": str(multipliers.bull),
        "kelly_lateral": str(multipliers.lateral),
        "kelly_bear": str(multipliers.bear),
        "calibration_summary": calibration_summary,
        "trades_summary": trades_summary,
    })

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": (
            f"Analyze the last {REFLECTION_TRIGGER} trades and produce:\n"
            "1. Recurring error patterns identified\n"
            "2. New heuristic candidates (prefix each with 'HEURISTIC:')\n"
            "3. Kelly multiplier adjustment recommendations\n"
            "4. Concept drift assessment\n"
        )},
    ]

    try:
        report = await chat_reflection(messages, temperature=0.3, max_tokens=3000)

        insert_reflection_report(report, REFLECTION_TRIGGER)
        await _extract_and_store_heuristics(report)

        logger.info("Reflection agent completed | report_length=%d chars", len(report))
        return report

    except Exception as e:
        logger.error("Reflection agent failed: %s", e)
        return None


async def _extract_and_store_heuristics(report: str) -> None:
    """Extrae heurísticas candidatas del reporte y las añade al banco."""
    lines = report.split("\n")
    for line in lines:
        if line.strip().startswith("HEURISTIC:"):
            text = line.replace("HEURISTIC:", "").strip()
            if len(text) > 20:
                add_guideline(text)
                logger.info("New heuristic added from reflection: %s", text[:80])


def _build_calibration_summary(histogram) -> str:
    lines = []
    for b in histogram:
        if b.n_trades > 0:
            lines.append(
                f"  [{b.lower:.2f}-{b.upper:.2f}]: n={b.n_trades} win_rate={b.win_rate:.1%} error={b.calibration_error:.3f}"
            )
    return "\n".join(lines) or "No calibration data available"


def _build_trades_summary(records) -> str:
    lines = []
    for r in records:
        lines.append(
            f"  trade={r['trade_id'][:8]} action={r['action']} result={r['result']} pnl={r['pnl_net']:.2f}"
        )
    return "\n".join(lines) or "No trade records"
