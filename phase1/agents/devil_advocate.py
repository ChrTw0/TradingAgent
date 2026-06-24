from __future__ import annotations

import json
import logging

from core.models.debate import DevilAdvocateOutput
from phase1.state import AgentState
from infrastructure.llm.client import chat_fast_json
from utils.prompt_loader import load_prompt

logger = logging.getLogger(__name__)


async def devil_advocate_node(state: AgentState) -> dict:
    """Nodo LangGraph: Abogado del Diablo.

    Emite JSON estructurado con premisas invalidadas y probabilidad ajustada.
    Solo se invoca si hay consenso sospechoso entre Bull y Bear.
    """
    market = state.market
    if market is None:
        return {"errors": ["devil_advocate: no market in state"]}

    system_prompt = load_prompt("phase1", "devil_advocate", variables={
        "market_question": market.question,
        "system_facts": state.system_facts or "No structured data available for this domain.",
        "news_summary": state.news_summary or "No news analysis available.",
        "sentiment_summary": state.sentiment_summary or "No sentiment analysis available.",
        "bull_argument": state.bull_argument,
        "bear_argument": state.bear_argument,
        "market_analysis": state.market_analysis,
        "active_guidelines": "\n".join(
            f"- [{g.weight:.2f}] {g.text}" for g in state.active_guidelines
        ),
        "top_experiences": "\n".join(
            f"- {e}" for e in state.top_experiences
        ),
    }, resolution_date=market.resolution_date)

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": (
            f"Market: {market.question}\n\n"
            f"BULL:\n{state.bull_argument}\n\n"
            f"BEAR:\n{state.bear_argument}"
        )},
    ]

    try:
        parsed = await chat_fast_json(messages, schema=DevilAdvocateOutput)
        serialized = json.dumps(parsed, ensure_ascii=False)
        logger.info(
            "devil_advocate done: adj_prob=%.2f adj_conf=%.2f",
            parsed["adjusted_probability"], parsed["adjusted_confidence"],
        )
        return {"devil_critique": serialized}
    except Exception as e:
        logger.error("devil_advocate failed: %s", e)
        return {"errors": [f"devil_advocate: {e}"]}
