"""Generación de embeddings.

Soporta dos backends configurables via EMBEDDING_BACKEND en .env:
- "llama"  — llama.cpp server local (recomendado, sin dependencias pesadas)
- "hf"     — HuggingFace SentenceTransformers local (requiere nomic + einops)

El backend "llama" consume el endpoint /v1/embeddings compatible con OpenAI,
apuntando a LLAMA_SERVER_URL (default: http://localhost:8080).
"""
from __future__ import annotations

import logging

import httpx

from config.settings import settings

logger = logging.getLogger(__name__)

_hf_model = None  # singleton para backend HF


# --- Backend: llama.cpp server ---

def _embed_llama(texts: list[str]) -> list[list[float]]:
    """Llama al endpoint /v1/embeddings del llama.cpp server."""
    url = f"{(settings.llama_server_url or 'http://localhost:8080').rstrip('/')}/v1/embeddings"
    model = settings.embedding_model or "nomic-embed-text-v2-moe"

    response = httpx.post(
        url,
        json={"input": texts, "model": model},
        timeout=30.0,
    )
    response.raise_for_status()
    data = response.json()
    # OpenAI format: {"data": [{"embedding": [...], "index": 0}, ...]}
    items = sorted(data["data"], key=lambda x: x["index"])
    return [item["embedding"] for item in items]


# --- Backend: HuggingFace local ---

def _get_hf_model():
    global _hf_model
    if _hf_model is None:
        try:
            from sentence_transformers import SentenceTransformer
            model_name = settings.embedding_model or "nomic-ai/nomic-embed-text-v2-moe"
            logger.info("Loading HF embedding model: %s", model_name)
            _hf_model = SentenceTransformer(model_name, trust_remote_code=True)
        except ImportError as e:
            raise ImportError(
                "HF embedding dependencies missing. Run: pip install nomic sentence-transformers einops"
            ) from e
    return _hf_model


def _embed_hf(texts: list[str]) -> list[list[float]]:
    model = _get_hf_model()
    vectors = model.encode(texts, normalize_embeddings=True, batch_size=32)
    return [v.tolist() for v in vectors]


# --- Interfaz pública ---

def _backend() -> str:
    return (settings.embedding_backend or "llama").lower()


def embed_text(text: str) -> list[float]:
    """Genera embedding de un texto."""
    return embed_batch([text])[0]


def embed_batch(texts: list[str]) -> list[list[float]]:
    """Genera embeddings en batch."""
    if not texts:
        return []
    backend = _backend()
    if backend == "llama":
        return _embed_llama(texts)
    if backend == "hf":
        return _embed_hf(texts)
    raise RuntimeError(f"EMBEDDING_BACKEND inválido: '{backend}'. Usa 'llama' o 'hf'.")
