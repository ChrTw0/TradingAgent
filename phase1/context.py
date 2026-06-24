from __future__ import annotations

import logging

from config.constants import (
    TOP_EXPERIENCES,
    TOP_GUIDELINES,
    COLLECTION_EXPERIENCES,
    COLLECTION_GUIDELINES,
)
from core.models.memory import WeightedHeuristic
from core.models.market import Market
from infrastructure.db.vector import vector_store
from infrastructure.llm.embeddings import embed_text

logger = logging.getLogger(__name__)


async def build_rag_context(market: Market) -> tuple[list[str], list[WeightedHeuristic]]:
    """Construye el contexto RAG para inyectar en el grafo de Fase 1.

    Busca en el vector store las experiencias pasadas y guidelines
    más similares al mercado actual, para alimentar al Trader y
    al Abogado del Diablo antes del debate.

    Args:
        market: Mercado que se va a analizar en este ciclo.

    Returns:
        Tuple con:
        - list[str]: snippets de experiencias similares (top N)
        - list[WeightedHeuristic]: guidelines activas más relevantes (top N)
    """
    query = f"{market.question} {market.category}"
    query_vector = embed_text(query)
    store = vector_store()

    experiences = _fetch_experiences(store, query_vector)
    guidelines = _fetch_guidelines(store, query_vector)

    logger.debug(
        "RAG context built: %d experiences, %d guidelines for market=%s",
        len(experiences), len(guidelines), market.market_id,
    )
    return experiences, guidelines


def _fetch_experiences(store, query_vector: list[float]) -> list[str]:
    """Recupera los snippets de experiencias más similares."""
    try:
        results = store.search(COLLECTION_EXPERIENCES, query_vector, top_k=TOP_EXPERIENCES)
        return [r.get("reasoning_snippet", "") for r in results if r.get("reasoning_snippet")]
    except Exception as e:
        logger.warning("Experience bank search failed: %s", e)
        return []


def _fetch_guidelines(store, query_vector: list[float]) -> list[WeightedHeuristic]:
    """Recupera las guidelines activas más relevantes."""
    try:
        results = store.search(COLLECTION_GUIDELINES, query_vector, top_k=TOP_GUIDELINES)
        guidelines = []
        for r in results:
            if r.get("text") and r.get("weight", 0) > 0.10:
                guidelines.append(WeightedHeuristic(
                    guideline_id=r.get("id", ""),
                    text=r["text"],
                    weight=r["weight"],
                    accuracy=r.get("accuracy"),
                ))
        return guidelines
    except Exception as e:
        logger.warning("Guideline bank search failed: %s", e)
        return []
