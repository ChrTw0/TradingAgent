from __future__ import annotations

import logging
import sys
from typing import Any, Protocol

from config.settings import settings

logger = logging.getLogger(__name__)


def _get_db_path() -> str:
    if not settings.vector_db_path:
        raise RuntimeError("VECTOR_DB_PATH not configured. Add it to your .env file.")
    return settings.vector_db_path


class VectorStore(Protocol):
    """Interfaz común para zvec (Linux/macOS) y LanceDB (fallback Windows)."""

    def upsert(self, collection: str, id: str, vector: list[float], metadata: dict) -> None: ...
    def search(self, collection: str, query_vector: list[float], top_k: int) -> list[dict]: ...
    def delete(self, collection: str, id: str) -> None: ...


class LanceDBStore:
    """Implementación con LanceDB — funciona en Windows, Linux y macOS."""

    def __init__(self) -> None:
        import lancedb
        self._db = lancedb.connect(_get_db_path())
        self._tables: dict[str, Any] = {}

    def _get_or_create_table(self, collection: str, vector_dim: int = 768):
        if collection not in self._tables:
            import pyarrow as pa
            schema = pa.schema([
                pa.field("id", pa.string()),
                pa.field("vector", pa.list_(pa.float32(), vector_dim)),
                pa.field("metadata", pa.string()),  # JSON serializado
            ])
            try:
                self._tables[collection] = self._db.open_table(collection)
            except Exception:
                self._tables[collection] = self._db.create_table(collection, schema=schema)
        return self._tables[collection]

    def upsert(self, collection: str, id: str, vector: list[float], metadata: dict) -> None:
        import json
        import pyarrow as pa
        table = self._get_or_create_table(collection, len(vector))
        data = pa.table({
            "id": [id],
            "vector": [vector],
            "metadata": [json.dumps(metadata)],
        })
        table.merge_insert("id").when_matched_update_all().when_not_matched_insert_all().execute(data)

    def search(self, collection: str, query_vector: list[float], top_k: int = 5) -> list[dict]:
        import json
        try:
            table = self._get_or_create_table(collection, len(query_vector))
            results = table.search(query_vector).limit(top_k).to_list()
            return [{"id": r["id"], **json.loads(r["metadata"]), "_distance": r["_distance"]} for r in results]
        except Exception as e:
            logger.warning("Vector search failed: %s", e)
            return []

    def delete(self, collection: str, id: str) -> None:
        try:
            table = self._get_or_create_table(collection)
            table.delete(f"id = '{id}'")
        except Exception as e:
            logger.warning("Vector delete failed: %s", e)


def get_vector_store() -> VectorStore:
    """Devuelve la implementación disponible según el sistema operativo.

    - Windows: LanceDB directamente (zvec no soporta Windows).
    - Linux/macOS: intenta zvec, cae a LanceDB si no está disponible.
    """
    if sys.platform == "win32":
        logger.info("Windows detected — using LanceDB vector store")
        return LanceDBStore()

    try:
        import zvec  # noqa: F401
        logger.info("zvec available — using zvec (fallback LanceDB until API stable)")
        # TODO: ZvecStore cuando zvec publique API Python estable
        return LanceDBStore()
    except ImportError:
        logger.info("zvec not available — using LanceDB vector store")
        return LanceDBStore()


_store: VectorStore | None = None


def vector_store() -> VectorStore:
    global _store
    if _store is None:
        _store = get_vector_store()
    return _store
