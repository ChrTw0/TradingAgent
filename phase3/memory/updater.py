from __future__ import annotations

import logging

from config.constants import COLLECTION_GUIDELINES
from core.models.trade import TradeRecord
from core.models.memory import Guideline
from infrastructure.db.vector import vector_store
from infrastructure.llm.embeddings import embed_text
from phase3.memory.experience_bank import store_experience
from phase3.memory.guideline_bank import update_guideline

logger = logging.getLogger(__name__)


async def update_memory(
    record: TradeRecord,
    regime: str,
    reasoning_snippet: str,
) -> None:
    """Punto de entrada único para actualizar toda la memoria tras un trade.

    Ejecuta en orden:
    1. Almacena la experiencia en el Experience Bank
    2. Recupera guidelines que se aplicaron en este trade
    3. Actualiza sus pesos según el resultado (Live-Evo α/β)

    Args:
        record:           TradeRecord resuelto.
        regime:           Régimen activo durante el trade.
        reasoning_snippet: Fragmento del razonamiento de Fase 1.
    """
    if not record.is_resolved:
        logger.warning("update_memory called on unresolved trade %s", record.trade.trade_id)
        return

    won = record.binary_outcome == 1

    # 1. Almacenar experiencia
    store_experience(record, regime, reasoning_snippet)

    # 2. Recuperar guidelines aplicadas (búsqueda semántica por el reasoning)
    guidelines = _fetch_applied_guidelines(reasoning_snippet)

    # 3. Actualizar pesos
    for guideline in guidelines:
        update_guideline(guideline, won=won)

    logger.info(
        "Memory updated | trade=%s | outcome=%s | guidelines_updated=%d",
        record.trade.trade_id, "WIN" if won else "LOSS", len(guidelines),
    )


def _fetch_applied_guidelines(reasoning_snippet: str) -> list[Guideline]:
    """Recupera las guidelines que probablemente se aplicaron en este razonamiento."""
    try:
        query_vector = embed_text(reasoning_snippet)
        store = vector_store()
        results = store.search(COLLECTION_GUIDELINES, query_vector, top_k=5)

        guidelines = []
        for r in results:
            if r.get("text") and r.get("weight", 0) > 0.0:
                guidelines.append(Guideline(
                    guideline_id=r["id"],
                    text=r["text"],
                    weight=r["weight"],
                    n_applications=r.get("n_applications", 0),
                    n_correct=r.get("n_correct", 0),
                    regime_context=r.get("regime_context"),
                ))
        return guidelines
    except Exception as e:
        logger.warning("Could not fetch applied guidelines: %s", e)
        return []
