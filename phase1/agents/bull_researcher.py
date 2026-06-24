from __future__ import annotations

import json
import logging

from core.models.debate import ResearcherOutput
from phase1.state import AgentState
from infrastructure.llm.client import chat_fast_json
from utils.prompt_loader import load_prompt

logger = logging.getLogger(__name__)


async def bull_researcher_node(state: AgentState) -> dict:
    """Nodo LangGraph: Investigador Alcista.

    Emite JSON estructurado con probabilidad, confianza y tesis concisa.
    Ronda 1: tesis independiente (sin ver al Bear).
    Ronda 2+: refuta el argumento Bear.
    """
    market = state.market
    if market is None:
        return {"errors": ["bull_researcher: no market in state"]}

    system_prompt = load_prompt("phase1", "bull_researcher", variables={
        "market_question": market.question,
        "system_facts": state.system_facts or "No structured data available for this domain.",
        "news_summary": state.news_summary,
        "sentiment_summary": state.sentiment_summary,
        "time_decay_summary": state.time_decay_summary,
        "bear_argument": state.bear_argument,
        "debate_round": str(state.debate_round),
    }, resolution_date=market.resolution_date)

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": f"Build the strongest YES case for: {market.question}"},
    ]

    try:
        parsed = await chat_fast_json(messages, schema=ResearcherOutput)
        serialized = json.dumps(parsed, ensure_ascii=False)
        logger.info(
            "bull_researcher done: round=%d prob=%.2f conf=%.2f",
            state.debate_round, parsed["estimated_probability"], parsed["confidence"],
        )
        return {"bull_argument": serialized}
    except Exception as e:
        logger.error("bull_researcher failed: %s", e)
        return {"errors": [f"bull_researcher: {e}"]}
