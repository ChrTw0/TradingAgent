from __future__ import annotations

import logging
from pathlib import Path

from config.settings import settings
from core.exceptions import EvaluationError

logger = logging.getLogger(__name__)


async def run_benchmark(episode: str | None = None) -> dict:
    """Ejecuta evaluación offline con PredictionMarketBench (Kalshi).

    Triggered por /backtest via Telegram o evaluación semanal automática.

    Args:
        episode: Episodio específico a evaluar (ej: "btc", "nfl").
                 Si None → evalúa todos los disponibles.

    Returns:
        Dict con métricas: sharpe, drawdown, maker_taker_ratio, fees_pct_pnl.

    Raises:
        EvaluationError: Si PredictionMarketBench no está instalado.
    """
    try:
        from predictionmarketbench import Benchmark, Agent
    except ImportError:
        raise EvaluationError(
            "PredictionMarketBench not installed. "
            "Run: git clone https://github.com/Oddpool/PredictionMarketBench && pip install -e '.[all]'"
        )

    if not settings.duckdb_path:
        raise EvaluationError("DUCKDB_PATH not configured — required for benchmark analytics")

    logger.info("Starting PredictionMarketBench evaluation | episode=%s", episode or "all")

    try:
        bench = Benchmark()
        episodes = [episode] if episode else bench.list_episodes()

        results = {}
        for ep in episodes:
            logger.info("Evaluating episode: %s", ep)
            result = bench.run(
                agent=_build_passive_agent(),
                episode=ep,
            )
            results[ep] = {
                "sharpe": result.sharpe_ratio,
                "max_drawdown": result.max_drawdown,
                "maker_taker_ratio": result.maker_taker_ratio,
                "fees_pct_pnl": result.fees_pct_pnl,
                "win_rate": result.win_rate,
            }
            logger.info(
                "Episode %s | sharpe=%.3f | drawdown=%.3f | fees_pct=%.2f%%",
                ep, result.sharpe_ratio, result.max_drawdown, result.fees_pct_pnl * 100,
            )

        return results

    except EvaluationError:
        raise
    except Exception as e:
        raise EvaluationError(f"Benchmark failed: {e}") from e


def _build_passive_agent():
    """Construye un agente pasivo baseline para comparación.

    El benchmark compara nuestro sistema vs RandomAgent y MomentumAgent.
    Este agente baseline sirve como referencia mínima.
    """
    try:
        from predictionmarketbench import PassiveAgent
        return PassiveAgent()
    except Exception:
        return None
