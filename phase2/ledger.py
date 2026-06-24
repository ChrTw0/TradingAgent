from __future__ import annotations

import logging
from datetime import datetime, UTC

from core.models.trade import Trade, TradeResult, TradeRecord
from infrastructure.db.sqlite import insert_trade, insert_trade_result
from utils.hash_utils import compute_trade_hash

logger = logging.getLogger(__name__)


def record_trade(trade: Trade) -> None:
    """Persiste un trade ejecutado en el Trade Ledger (SQLite + SHA-256)."""
    insert_trade({
        "trade_id": trade.trade_id,
        "cycle_id": trade.cycle_id,
        "market_id": trade.market_id,
        "condition_id": trade.condition_id,
        "action": trade.action,
        "order_type": trade.order_type,
        "entry_price": trade.entry_price,
        "sizing_usdc": trade.sizing_usdc,
        "kelly_f": trade.kelly_f,
        "fees_paid": trade.fees_paid,
        "status": trade.status,
        "abort_reason": trade.abort_reason,
        "shock_guard": int(trade.shock_guard_triggered),
        "estimated_probability": trade.estimated_probability,
        "timestamp_entry": trade.timestamp_entry.isoformat(),
        "domain": trade.domain,
        "resolution_date": trade.resolution_date.isoformat() if trade.resolution_date else None,
        "market_question": trade.market_question,
    })
    logger.info("Trade recorded | trade_id=%s | status=%s", trade.trade_id, trade.status)


def record_result(result: TradeResult) -> None:
    """Persiste el resultado de un trade resuelto en el Ledger."""
    insert_trade_result({
        "trade_id": result.trade_id,
        "market_id": result.market_id,
        "result": result.result,
        "resolution_price": result.resolution_price,
        "pnl_gross": result.pnl_gross,
        "pnl_net": result.pnl_net,
        "fees_total": result.fees_total,
        "timestamp_resolution": result.timestamp_resolution.isoformat(),
    })
    logger.info(
        "Trade result recorded | trade_id=%s | result=%s | pnl_net=%.2f",
        result.trade_id, result.result, result.pnl_net,
    )


def build_trade_id(
    market_id: str,
    action: str,
    estimated_probability: float,
    sizing_usdc: float,
) -> str:
    """Genera el SHA-256 que identifica unívocamente un trade."""
    return compute_trade_hash(
        market_id=market_id,
        action=action,
        estimated_probability=estimated_probability,
        sizing_usdc=sizing_usdc,
        timestamp=datetime.now(UTC),
    )
