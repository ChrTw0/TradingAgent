from __future__ import annotations

import logging

from phase1.state import AgentState
from phase1.tools import get_market_data, get_macro_context, get_top_holders_tool
from infrastructure.llm.client import chat_fast_with_tools
from utils.prompt_loader import load_prompt

logger = logging.getLogger(__name__)

_TOOLS = [get_market_data, get_macro_context, get_top_holders_tool]


async def market_analyst_node(state: AgentState) -> dict:
    """Nodo LangGraph: Analista de Mercado de Predicción.

    Usa tool calling real: el LLM invoca herramientas de Polymarket
    y CoinGecko para analizar microestructura, whales y macro.
    """
    market = state.market
    if market is None:
        return {"errors": ["market_analyst: no market in state"]}

    resolution_rules = state.resolution_rules
    rules_block = (
        f"## Contract Resolution Rules\n{resolution_rules}\n\n"
        f"Use these rules to understand what specific condition the market price reflects. "
        f"Factor the resolution specificity into your microstructure edge estimate.\n"
        if resolution_rules else ""
    )

    system_prompt = load_prompt("phase1", "market_analyst", variables={
        "market_question": market.question,
        "market_id": market.market_id,
        "volume_24h": str(market.volume_24h_usdc),
        "days_to_resolution": str(round(market.days_to_resolution, 1)),
        "resolution_rules": rules_block,
    }, resolution_date=market.resolution_date)

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"Analyze market microstructure for: {market.question} (ID: {market.market_id})"},
    ]

    try:
        summary = await chat_fast_with_tools(messages, tools=_TOOLS)
        logger.info("market_analyst done: %d chars", len(summary))
        return {"market_analysis": summary}
    except Exception as e:
        logger.error("market_analyst failed: %s", e)
        return {"errors": [f"market_analyst: {e}"]}
