from __future__ import annotations

import logging
from collections import defaultdict

from config.constants import CALIBRATION_WINDOW, CALIBRATION_BUCKETS
from core.models.metrics import CalibrationBucket, SharpeResult
from infrastructure.db.sqlite import get_rolling_brier
from infrastructure.db.duckdb import get_sharpe_rolling, get_max_drawdown

logger = logging.getLogger(__name__)


def compute_calibration_histogram() -> list[CalibrationBucket]:
    """Calcula el histograma de calibración rolling.

    Agrupa los últimos CALIBRATION_WINDOW trades en buckets de confianza
    y compara la confianza declarada vs el win rate real.

    Returns:
        Lista de CalibrationBucket con win rate y error de calibración.
    """
    rows = get_rolling_brier(window=CALIBRATION_WINDOW)

    buckets: dict[tuple, list[int]] = defaultdict(list)
    for row in rows:
        prob = row["estimated_probability"]
        outcome = row["binary_outcome"]
        for lower, upper in CALIBRATION_BUCKETS:
            if lower <= prob < upper:
                buckets[(lower, upper)].append(outcome)
                break

    result = []
    for lower, upper in CALIBRATION_BUCKETS:
        outcomes = buckets.get((lower, upper), [])
        bucket = CalibrationBucket(lower=lower, upper=upper)
        bucket.n_trades = len(outcomes)
        bucket.n_correct = sum(outcomes)
        if outcomes:
            bucket.avg_brier = sum((prob - o) ** 2 for prob, o in zip(
                [(lower + upper) / 2] * len(outcomes), outcomes
            )) / len(outcomes)
        result.append(bucket)

    _log_calibration(result)
    return result


def compute_portfolio_metrics(window: int = 20) -> SharpeResult:
    """Calcula métricas de portafolio rolling sobre los últimos N trades."""
    sharpe = get_sharpe_rolling(window)
    drawdown = get_max_drawdown(window)

    rows = get_rolling_brier(window=window)
    avg_brier = sum(r["score"] for r in rows) / len(rows) if rows else None
    win_rate = sum(r["binary_outcome"] for r in rows) / len(rows) if rows else None

    return SharpeResult(
        window_trades=window,
        sharpe_ratio=sharpe,
        max_drawdown=drawdown,
        win_rate=win_rate,
        avg_brier_score=avg_brier,
    )


def get_sizing_correction(buckets: list[CalibrationBucket]) -> dict[tuple, float]:
    """Calcula factores de corrección de sizing por bucket de confianza.

    Si un bucket declara X% de confianza pero solo acierta Y%,
    la corrección es (Y - X) — negativa si sobreestima.

    Returns:
        Dict {(lower, upper): correction_factor}
    """
    corrections = {}
    for bucket in buckets:
        if bucket.calibration_error is not None and abs(bucket.calibration_error) > 0.05:
            corrections[(bucket.lower, bucket.upper)] = -bucket.calibration_error
            logger.warning(
                "Calibration error in bucket [%.2f-%.2f]: declared=%.0f%% actual=%.0f%% → correction=%.3f",
                bucket.lower, bucket.upper,
                (bucket.lower + bucket.upper) / 2 * 100,
                (bucket.win_rate or 0) * 100,
                -bucket.calibration_error,
            )
    return corrections


def _log_calibration(buckets: list[CalibrationBucket]) -> None:
    for b in buckets:
        if b.n_trades > 0:
            logger.info(
                "Calibration [%.2f-%.2f] | n=%d | win_rate=%.1f%% | error=%.3f",
                b.lower, b.upper, b.n_trades,
                (b.win_rate or 0) * 100,
                b.calibration_error or 0,
            )
