from __future__ import annotations

from langchain_core.tools import tool

from infrastructure.news.scraper import scrape_article


@tool
async def scrape_article_tool(url: str, mode: str = "simple") -> str:
    """Extrae el texto completo de un artículo web dado su URL.

    Usa este tool después de searxng_search para obtener el contenido
    completo de los artículos más relevantes.

    Args:
        url:  URL del artículo a extraer.
        mode: Modo de scraping:
              - "simple"   → sitios normales (rápido)
              - "stealthy" → sitios con anti-bot / Cloudflare
              - "dynamic"  → sitios con JavaScript pesado

    Returns:
        Texto limpio del artículo, o string vacío si falla.
    """
    return await scrape_article(url=url, mode=mode)  # type: ignore[arg-type]
