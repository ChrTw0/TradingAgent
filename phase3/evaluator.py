from __future__ import annotations

import logging

from config.constants import MAX_FEE_RATIO
from core.models.trade import TradeRecord
from core.models.metrics import BrierScore, SharpeResult
from core.exceptions import EvaluationError
from infrastructure.db.sqlite import insert_brier_score
from infrastructure.db.duckdb import upsert_trade_analytic

logger = logging.getLogger(__name__)


def evaluate(record: TradeRecord) -> BrierScore:
    """Evalúa un trade resuelto y persiste sus métricas.

    Calcula:
    1. Brier Score del trade
    2. Edge realizado vs edge estimado
    3. Eficiencia de ejecución (fees / profit bruto)

    Args:
        record: TradeRecord con trade + resultado resuelto.

    Returns:
        BrierScore calculado para este trade.

    Raises:
        EvaluationError: Si el trade no está resuelto.
    """
    if not record.is_resolved:
        raise EvaluationError(f"Trade {record.trade.trade_id} is not resolved yet")

    outcome = record.binary_outcome
    trade = record.trade
    result = record.result

    # 1. Brier Score
    brier = BrierScore.compute(
        trade_id=trade.trade_id,
        estimated_probability=trade.entry_price,  # prob estimada al momento del trade
        binary_outcome=outcome,
    )
    insert_brier_score(
        trade_id=brier.trade_id,
        estimated_prob=brier.estimated_probability,
        outcome=brier.binary_outcome,
        score=brier.score,
    )

    # 2. Edge realizado
    edge_estimated = trade.entry_price - trade.kelly_f  # aproximación
    edge_realized = outcome - trade.entry_price

    # 3. Eficiencia de ejecución
    fee_efficiency = (
        result.fees_total / result.pnl_gross
        if result.pnl_gross > 0 else 1.0
    )
    if fee_efficiency > MAX_FEE_RATIO:
        logger.warning(
            "Inefficient trade | trade=%s | fee_ratio=%.2%",
            trade.trade_id, fee_efficiency,
        )

    # 4. Persistir en DuckDB para analytics
    upsert_trade_analytic({
        "trade_id": trade.trade_id,
        "market_id": trade.market_id,
        "action": trade.action,
        "regime": None,  # se enriquece desde el orchestrator
        "entry_price": trade.entry_price,
        "sizing_usdc": trade.sizing_usdc,
        "kelly_f": trade.kelly_f,
        "fees_paid": trade.fees_paid,
        "result": result.result,
        "pnl_net": result.pnl_net,
        "brier_score": brier.score,
        "estimated_prob": trade.entry_price,
        "market_prob": trade.entry_price,
        "edge": edge_estimated,
        "days_to_resolution": None,
        "timestamp_entry": trade.timestamp_entry,
        "timestamp_resolution": result.timestamp_resolution,
    })

    logger.info(
        "Evaluation done | trade=%s | brier=%.4f | edge_realized=%.3f | fee_ratio=%.2f",
        trade.trade_id, brier.score, edge_realized, fee_efficiency,
    )
    return brier
