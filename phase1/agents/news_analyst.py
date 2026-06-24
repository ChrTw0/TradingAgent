from __future__ import annotations

import logging

from phase1.state import AgentState
from phase1.tools import searxng_search, scrape_article_tool
from infrastructure.llm.client import chat_fast_with_tools
from utils.prompt_loader import load_prompt

logger = logging.getLogger(__name__)

_TOOLS = [searxng_search, scrape_article_tool]


async def news_analyst_node(state: AgentState) -> dict:
    """Nodo LangGraph: Analista de Noticias & Macro.

    Usa tool calling real: el LLM decide qué buscar en SearXNG
    y qué artículos scrapear para obtener contexto completo.
    """
    market = state.market
    if market is None:
        return {"errors": ["news_analyst: no market in state"]}

    resolution_rules = state.resolution_rules
    rules_block = (
        f"## Contract Resolution Rules\n{resolution_rules}\n\n"
        f"Use these rules to understand the exact condition that resolves this contract. "
        f"Search for news directly relevant to this specific condition.\n"
        if resolution_rules else ""
    )

    system_prompt = load_prompt("phase1", "news_analyst", variables={
        "market_question": market.question,
        "market_category": market.category,
        "days_to_resolution": str(round(market.days_to_resolution, 1)),
        "resolution_rules": rules_block,
    }, resolution_date=market.resolution_date)

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"Analyze news for market: {market.question}"},
    ]

    try:
        summary = await chat_fast_with_tools(messages, tools=_TOOLS)
        logger.info("news_analyst done: %d chars", len(summary))
        return {"news_summary": summary}
    except Exception as e:
        logger.error("news_analyst failed: %s", e)
        return {"errors": [f"news_analyst: {e}"]}
