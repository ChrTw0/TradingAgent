from __future__ import annotations

from langchain_core.tools import tool

from infrastructure.news.searxng import search


@tool
async def searxng_search(
    query: str,
    max_results: int = 10,
    time_range: str = "week",
) -> list[dict]:
    """Busca noticias relevantes sobre un tema usando SearXNG self-hosted.

    Usa este tool cuando necesites información reciente sobre eventos,
    noticias o contexto externo relacionado con un mercado de predicción.

    Args:
        query:       Término de búsqueda en inglés.
        max_results: Número máximo de resultados (default 10).
        time_range:  Rango temporal de las noticias:
                     - "day"   → últimas 24 horas (partidos de hoy, noticias de última hora)
                     - "week"  → última semana (default, balance entre frescura y volumen)
                     - "month" → último mes (contexto histórico reciente)
                     Use "day" para eventos deportivos, precios, o noticias de última hora.

    Returns:
        Lista de artículos con keys: title, url, content, engine.
    """
    return await search(query=query, max_results=max_results, trusted_only=False, time_range=time_range)
