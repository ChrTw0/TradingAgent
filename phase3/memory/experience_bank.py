from __future__ import annotations

import logging

from config.constants import COLLECTION_EXPERIENCES
from core.models.memory import Experience
from core.models.trade import TradeRecord
from core.exceptions import MemoryBankError
from infrastructure.db.vector import vector_store
from infrastructure.llm.embeddings import embed_text

logger = logging.getLogger(__name__)


def store_experience(record: TradeRecord, regime: str, reasoning_snippet: str) -> Experience:
    """Almacena un trade resuelto en el Experience Bank con su embedding.

    Args:
        record:           TradeRecord con trade + resultado.
        regime:           Régimen de mercado en el momento del trade.
        reasoning_snippet: Fragmento clave del razonamiento de Fase 1.

    Returns:
        Experience creada y almacenada.

    Raises:
        MemoryBankError: Si falla la escritura en el vector store.
    """
    if not record.is_resolved:
        raise MemoryBankError(f"Trade {record.trade.trade_id} is not resolved")

    semantic_summary = _build_semantic_summary(record, regime)
    embedding = embed_text(semantic_summary)

    experience = Experience(
        trade_id=record.trade.trade_id,
        market_id=record.trade.market_id,
        regime=regime,
        semantic_summary=semantic_summary,
        reasoning_snippet=reasoning_snippet,
        embedding=embedding,
        outcome=record.binary_outcome,
        brier_score=(record.binary_outcome - record.trade.entry_price) ** 2,
    )

    try:
        store = vector_store()
        store.upsert(
            collection=COLLECTION_EXPERIENCES,
            id=experience.trade_id,
            vector=embedding,
            metadata={
                "market_id": experience.market_id,
                "regime": experience.regime,
                "semantic_summary": experience.semantic_summary,
                "reasoning_snippet": experience.reasoning_snippet,
                "outcome": experience.outcome,
                "brier_score": experience.brier_score,
                "confidence_weight": experience.confidence_weight,
            },
        )
        logger.info("Experience stored | trade=%s | outcome=%d", experience.trade_id, experience.outcome)
        return experience
    except Exception as e:
        raise MemoryBankError(f"Failed to store experience: {e}") from e


def _build_semantic_summary(record: TradeRecord, regime: str) -> str:
    """Construye el resumen semántico del trade para embedding."""
    trade = record.trade
    result = record.result
    return (
        f"Market: {trade.market_id} | Action: {trade.action} | Regime: {regime} | "
        f"Entry price: {trade.entry_price:.3f} | Sizing: {trade.sizing_usdc:.2f} USDC | "
        f"Result: {result.result} | PnL net: {result.pnl_net:.2f} USDC"
    )
