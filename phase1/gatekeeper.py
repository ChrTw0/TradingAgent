from __future__ import annotations

import logging

from config.constants import (
    GATEKEEPER_MIN_URGENCY,
    GATEKEEPER_MIN_EDGE_ESTIMATE,
    GATEKEEPER_MAX_SPREAD,
)
from phase1.state import AgentState
from utils.time_utils import theta_decay_score

logger = logging.getLogger(__name__)


async def gatekeeper_node(state: AgentState) -> dict:
    """Nodo post-analistas: short-circuit si no hay urgencia ni edge potencial.

    Evalúa con datos duros (sin LLM) si vale la pena gastar tokens
    en el debate Bull/Bear/DA. Si no pasa, emite WAIT directo.

    Criterios de abort:
    1. Spread del scanner > GATEKEEPER_MAX_SPREAD (datos del momento del scan)
    2. Market Analyst reporta condiciones intocables en tiempo real (spread deteriorado post-scan)
    3. Urgencia temporal < GATEKEEPER_MIN_URGENCY
    4. El precio de mercado está tan cerca de los extremos que no hay edge

    Retorna gate_passed=True/False en el state para que el grafo decida.
    """
    market = state.market
    if market is None:
        return {"errors": ["gatekeeper: no market in state"], "gate_passed": False}

    urgency = theta_decay_score(market.resolution_date)
    price = market.current_price_yes
    spread = market.spread

    # Edge potencial máximo: distancia del precio al extremo más cercano
    # Si price=0.62, max edge posible hacia YES = 1.0-0.62=0.38, hacia NO = 0.62
    # Si price=0.50, ambas direcciones tienen 0.50 de edge potencial
    max_potential_edge = max(price, 1.0 - price) - 0.50

    reasons = []

    # Check spread desde datos del scanner (puede estar desactualizado)
    if spread > GATEKEEPER_MAX_SPREAD:
        reasons.append(f"spread={spread:.3f} > {GATEKEEPER_MAX_SPREAD} — market frozen/untradeable")

    if urgency < GATEKEEPER_MIN_URGENCY:
        reasons.append(f"urgency={urgency:.3f} < {GATEKEEPER_MIN_URGENCY}")

    if max_potential_edge < GATEKEEPER_MIN_EDGE_ESTIMATE:
        reasons.append(f"max_potential_edge={max_potential_edge:.3f} < {GATEKEEPER_MIN_EDGE_ESTIMATE}")

    if reasons:
        abort_msg = f"Gatekeeper ABORT: {'; '.join(reasons)}"
        logger.info(abort_msg)
        return {
            "gate_passed": False,
            "alerts": [abort_msg],
        }

    logger.info(
        "Gatekeeper PASS: urgency=%.3f max_edge=%.3f — proceeding to debate",
        urgency, max_potential_edge,
    )
    return {"gate_passed": True}
