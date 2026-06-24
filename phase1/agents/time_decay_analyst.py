from __future__ import annotations

import logging

from phase1.state import AgentState
from infrastructure.llm.client import chat_fast
from utils.prompt_loader import load_prompt
from utils.time_utils import theta_decay_score, capital_lock_penalty

logger = logging.getLogger(__name__)


async def time_decay_analyst_node(state: AgentState) -> dict:
    """Nodo LangGraph: Time Decay & Resolution Analyst.

    Calcula costo de inmovilizacion de capital vs retorno esperado.
    Independiente de otros analistas — corre en paralelo.
    """
    market = state.market
    if market is None:
        return {"errors": ["time_decay_analyst: no market in state"]}

    urgency = theta_decay_score(market.resolution_date)
    kelly_penalty = capital_lock_penalty(market.resolution_date)

    system_prompt = load_prompt("phase1", "time_decay_analyst", variables={
        "market_question": market.question,
        "days_to_resolution": str(round(market.days_to_resolution, 1)),
        "urgency_score": str(round(urgency, 3)),
        "kelly_penalty": str(round(kelly_penalty, 2)),
        "resolution_date": market.resolution_date.strftime("%Y-%m-%d"),
    }, resolution_date=market.resolution_date)

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": (
            f"Market: {market.question}\n"
            f"Days to resolution: {round(market.days_to_resolution, 1)}\n"
            f"Urgency score: {round(urgency, 3)}\n"
            f"Capital lock penalty: {round(kelly_penalty, 2)}"
        )},
    ]

    try:
        summary = await chat_fast(messages)
        logger.info("time_decay_analyst done: urgency=%.3f penalty=%.2f", urgency, kelly_penalty)
        return {
            "time_decay_summary": summary,
            "alerts": [f"High capital lock penalty ({kelly_penalty})"] if kelly_penalty < 1.0 else [],
        }
    except Exception as e:
        logger.error("time_decay_analyst failed: %s", e)
        return {"errors": [f"time_decay_analyst: {e}"]}
