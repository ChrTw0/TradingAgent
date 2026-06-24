from __future__ import annotations

import json
import logging

from config.constants import MIN_CONFIDENCE, MIN_EDGE
from core.models.signal import Signal
from phase1.state import AgentState
from infrastructure.llm.client import chat_reasoning_json
from phase2.position import kelly_fraction
from utils.prompt_loader import load_prompt
from utils.time_utils import theta_decay_score

logger = logging.getLogger(__name__)


def _kelly_f_lower(da_adj_prob: float | None, market_price: float) -> str:
    """Calcula f* Kelly usando DA.adjusted_probability como estimación central.

    El DA ya es el proxy conservador — no se aplica penalización adicional.
    Perspectiva correcta YES/NO: NO invierte token_price y p_belief.

    Si DA adj no disponible, devuelve 'N/A'.
    """
    if da_adj_prob is None:
        return "N/A"
    f_yes = kelly_fraction(market_price, da_adj_prob)
    f_no  = kelly_fraction(1.0 - market_price, 1.0 - da_adj_prob)
    return f"YES:{f_yes:.3f} NO:{f_no:.3f}"


def _parse_da_adj_prob(devil_critique: str) -> float | None:
    """Extrae adjusted_probability del JSON del DA. Devuelve None si no disponible."""
    if not devil_critique:
        return None
    try:
        d = json.loads(devil_critique) if isinstance(devil_critique, str) else devil_critique
        val = d.get("adjusted_probability")
        return float(val) if val is not None else None
    except Exception:
        return None


async def trader_node(state: AgentState) -> dict:
    """Nodo LangGraph: Agente Trader — decision final.

    Recibe la sintesis completa del debate y produce:
    - Documento de Evidencia unificado
    - Signal final: YES / NO / WAIT
    - Probabilidad estimada y nivel de confianza calibrado

    Usa chat_reasoning_json para obtener JSON validado.
    """
    market = state.market
    if market is None:
        return {"errors": ["trader: no market in state"]}

    da_adj = _parse_da_adj_prob(state.devil_critique)
    kelly_f_lower_val = _kelly_f_lower(da_adj, market.implied_probability)

    system_prompt = load_prompt("phase1", "trader", variables={
        "market_question": market.question,
        "market_id": market.market_id,
        "days_to_resolution": str(round(market.days_to_resolution, 1)),
        "regime": state.regime.regime if state.regime else "UNKNOWN",
        "regime_multiplier": str(state.regime.multiplier if state.regime else 1.0),
        "brier_score": str(state.brier_score_rolling or "N/A"),
        "news_summary": state.news_summary,
        "sentiment_summary": state.sentiment_summary,
        "time_decay_summary": state.time_decay_summary,
        "bull_argument": state.bull_argument,
        "bear_argument": state.bear_argument,
        "devil_critique": state.devil_critique,
        "active_guidelines": "\n".join(
            f"- [{g.weight:.2f}] {g.text}" for g in state.active_guidelines
        ),
        "top_experiences": "\n".join(f"- {e}" for e in state.top_experiences),
        "min_confidence": str(MIN_CONFIDENCE),
        "min_edge": str(MIN_EDGE),
        "market_price": f"{market.implied_probability:.2f}",
        "kelly_f_lower": kelly_f_lower_val,
    }, resolution_date=market.resolution_date)

    messages = [
        {"role": "system", "content": system_prompt},
        {"role": "user", "content": (
            "Based on all evidence, produce a final trading decision in JSON format:\n"
            "{\n"
            '  "action": "YES" | "NO" | "WAIT",\n'
            '  "confidence": float (0.0-1.0),\n'
            '  "estimated_probability": float (0.0-1.0),\n'
            '  "reasoning": "string"\n'
            "}"
        )},
    ]

    try:
        decision = await chat_reasoning_json(messages)

        signal = Signal(
            market_id=market.market_id,
            no_token_id=market.no_token_id,
            action=decision["action"],
            confidence=decision["confidence"],
            estimated_probability=decision["estimated_probability"],
            market_probability=market.implied_probability,
            regime=state.regime.regime if state.regime else "LATERAL",
            temporal_urgency=_extract_urgency(state),
            reasoning=decision.get("reasoning", ""),
            alerts=state.alerts,
        )

        logger.info(
            "trader decision: %s | confidence=%.2f | edge=%.3f",
            signal.action, signal.confidence, signal.edge,
        )
        return {"signal": signal}

    except Exception as e:
        logger.error("trader failed: %s", e)
        return {"errors": [f"trader: {e}"]}


def _extract_urgency(state: AgentState) -> float:
    """Extrae urgencia temporal del mercado."""
    if state.market:
        return theta_decay_score(state.market.resolution_date)
    return 0.5
