from __future__ import annotations

import logging

from phase1.state import AgentState
from phase1.tools import searxng_search
from infrastructure.llm.client import chat_fast_with_tools
from utils.prompt_loader import load_prompt

logger = logging.getLogger(__name__)

_TOOLS = [searxng_search]


async def sentiment_analyst_node(state: AgentState) -> dict:
    """Nodo LangGraph: Analista de Sentimiento.

    Usa tool calling real: el LLM decide qué buscar en SearXNG
    para detectar sentimiento, narrativas y manipulación.
    """
    market = state.market
    if market is None:
        return {"errors": ["sentiment_analyst: no market in state"]}

    system_prompt = load_prompt("phase1", "sentiment_analyst", variables={
        "market_question": market.question,
        "market_category": market.category,
        "news_summary": state.news_summary,
    }, resolution_date=market.resolution_date)

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"Analyze sentiment for market: {market.question}"},
    ]

    try:
        summary = await chat_fast_with_tools(messages, tools=_TOOLS)
        logger.info("sentiment_analyst done: %d chars", len(summary))
        return {"sentiment_summary": summary}
    except Exception as e:
        logger.error("sentiment_analyst failed: %s", e)
        return {"errors": [f"sentiment_analyst: {e}"]}
