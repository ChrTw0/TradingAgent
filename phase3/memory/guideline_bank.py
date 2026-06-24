from __future__ import annotations

import logging
import uuid

from config.constants import COLLECTION_GUIDELINES, PURGE_WEIGHT_THRESHOLD
from core.models.memory import Guideline
from core.exceptions import MemoryBankError
from infrastructure.db.vector import vector_store
from infrastructure.llm.embeddings import embed_text

logger = logging.getLogger(__name__)


def add_guideline(text: str, regime_context: str | None = None) -> Guideline:
    """Añade una nueva heurística al Meta-Guideline Bank con peso inicial 0.5.

    Args:
        text:           Descripción de la heurística en lenguaje natural.
        regime_context: Régimen al que aplica (opcional).

    Returns:
        Guideline creada y almacenada.
    """
    embedding = embed_text(text)
    guideline = Guideline(
        guideline_id=str(uuid.uuid4()),
        text=text,
        embedding=embedding,
        regime_context=regime_context,
    )
    _persist(guideline)
    logger.info("Guideline added | id=%s | text=%s", guideline.guideline_id, text[:60])
    return guideline


def update_guideline(guideline: Guideline, won: bool) -> None:
    """Actualiza el peso de una heurística según el resultado del trade.

    Aplica política Live-Evo (arXiv:2602.02369):
    - WIN  → reinforce (α = 0.15)
    - LOSS → decay    (β = 0.20)
    Si el peso cae bajo el umbral → purgar.
    """
    if won:
        guideline.reinforce()
    else:
        guideline.decay()

    if guideline.should_purge:
        purge_guideline(guideline.guideline_id)
        logger.info("Guideline purged | id=%s | weight=%.3f", guideline.guideline_id, guideline.weight)
        return

    _persist(guideline)
    logger.debug(
        "Guideline updated | id=%s | weight=%.3f | accuracy=%s",
        guideline.guideline_id, guideline.weight, guideline.accuracy,
    )


def purge_guideline(guideline_id: str) -> None:
    """Elimina una heurística del banco (olvido selectivo Live-Evo)."""
    try:
        store = vector_store()
        store.delete(COLLECTION_GUIDELINES, guideline_id)
    except Exception as e:
        raise MemoryBankError(f"Failed to purge guideline {guideline_id}: {e}") from e


def _persist(guideline: Guideline) -> None:
    """Upsert de la guideline en el vector store."""
    try:
        store = vector_store()
        store.upsert(
            collection=COLLECTION_GUIDELINES,
            id=guideline.guideline_id,
            vector=guideline.embedding or embed_text(guideline.text),
            metadata={
                "text": guideline.text,
                "weight": guideline.weight,
                "n_applications": guideline.n_applications,
                "n_correct": guideline.n_correct,
                "accuracy": guideline.accuracy,
                "regime_context": guideline.regime_context,
            },
        )
    except Exception as e:
        raise MemoryBankError(f"Failed to persist guideline: {e}") from e
