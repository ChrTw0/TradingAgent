from __future__ import annotations

import logging

import aiohttp

from config.settings import settings
from utils.retry import async_retry
from utils.url_utils import filter_urls

logger = logging.getLogger(__name__)


def _get_base_url() -> str:
    if not settings.searxng_url:
        raise RuntimeError("SEARXNG_URL not configured. Add it to your .env file.")
    return settings.searxng_url


@async_retry(max_attempts=3, delay_seconds=1.0)
async def search(
    query: str,
    max_results: int = 10,
    trusted_only: bool = True,
    engines: list[str] | None = None,
    time_range: str = "week",
    categories: str = "news",
) -> list[dict]:
    """Busca noticias en SearXNG self-hosted.

    Args:
        query:        Término de búsqueda.
        max_results:  Número máximo de resultados a devolver.
        trusted_only: Si True, filtra solo dominios confiables.
        engines:      Lista de motores específicos (None = usa defaults de settings.yml).
        time_range:   Rango temporal: "day" | "week" | "month" | "year".
        categories:   Categorías SearXNG: "news" | "general" | "news,general".

    Returns:
        Lista de dicts con keys: title, url, content, engine.
    """
    params: dict = {
        "q": query,
        "format": "json",
        "language": "en",
        "time_range": time_range,
        "categories": categories,
    }
    # Engines confiables para noticias recientes si no se especifican
    _default_news_engines = ["bing news", "duckduckgo news", "brave"]
    params["engines"] = ",".join(engines if engines else _default_news_engines)

    async with aiohttp.ClientSession() as session:
        async with session.get(
            f"{_get_base_url()}/search",
            params=params,
            timeout=aiohttp.ClientTimeout(total=15),
        ) as resp:
            resp.raise_for_status()
            data = await resp.json()

    results = data.get("results", [])

    filtered = []
    for r in results:
        url = r.get("url", "")
        urls_ok = filter_urls([url], trusted_only=trusted_only)
        if urls_ok:
            filtered.append({
                "title": r.get("title", ""),
                "url": urls_ok[0],
                "content": r.get("content", ""),
                "engine": r.get("engine", ""),
            })

    logger.debug("SearXNG: query=%r → %d/%d results kept", query, len(filtered), len(results))
    return filtered[:max_results]
