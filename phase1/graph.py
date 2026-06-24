from __future__ import annotations

import asyncio
import json
import logging
import uuid

from langgraph.graph import StateGraph, START, END

from config.constants import (
    DEBATE_ROUNDS_DEFAULT,
    GATEKEEPER_MAX_SPREAD,
)
from core.models.market import Market
from core.models.signal import Signal
from core.models.regime import RegimeMultipliers
from phase1.state import AgentState
from phase1.context import build_rag_context
from phase1.regime.detector import detect_regime
from phase1.domain.enricher import fetch_system_facts
from infrastructure.market.gamma import get_market_description
from phase1.gatekeeper import gatekeeper_node
from phase1.agents import (
    news_analyst_node,
    sentiment_analyst_node,
    market_analyst_node,
    time_decay_analyst_node,
    bull_researcher_node,
    bear_researcher_node,
    devil_advocate_node,
    trader_node,
)
from utils.time_utils import theta_decay_score

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Pre-gate — abort sin LLM antes de los analistas
# ---------------------------------------------------------------------------

async def _pre_gate_node(state: AgentState) -> dict:
    """Verifica condiciones de abort basadas en el spread real del CLOB (sin LLM).

    El spread en market.spread viene de get_prices (CLOB sampling) — es el spread
    real verificado en el momento del scan. No necesita re-consultar el CLOB.
    """
    market = state.market
    if market is None:
        return {"gate_passed": False, "alerts": ["pre_gate: no market"]}

    if market.spread > GATEKEEPER_MAX_SPREAD:
        msg = (
            f"Pre-gate ABORT: spread={market.spread:.4f} > {GATEKEEPER_MAX_SPREAD} "
            f"— market frozen/untradeable"
        )
        logger.info(msg)
        return {"gate_passed": False, "alerts": [msg]}

    logger.info("Pre-gate passed | spread=%.4f", market.spread)
    return {"gate_passed": True}


def _pre_gate_decision(state: AgentState) -> str:
    """Post-pre-gate: continuar a analistas o abortar directamente."""
    return "analysts" if state.gate_passed else "abort"


# ---------------------------------------------------------------------------
# Nodos compuestos — paralelismo via asyncio.gather, no fan-out del grafo
# ---------------------------------------------------------------------------

async def _analysts_node(state: AgentState) -> dict:
    """Ejecuta los 4 analistas en paralelo dentro de un único nodo LangGraph.

    news → sentiment tienen dependencia serial.
    market y time_decay son independientes — corren en paralelo con news.

    Usar asyncio.gather aquí en lugar de fan-out del grafo elimina el
    problema de nodos duplicados por múltiples edges entrantes.
    """
    logger.info("Analysts started (parallel internal)")

    # Rama 1: news (serial → sentiment)
    async def _news_then_sentiment(state: AgentState) -> dict:
        news_result = await news_analyst_node(state)
        # Construir state parcial con news para pasarlo a sentiment
        from phase1.state import AgentState as _State
        partial = _State(
            **{**state.model_dump(), **news_result}
        )
        sentiment_result = await sentiment_analyst_node(partial)
        return {**news_result, **sentiment_result}

    # Correr las 3 ramas en paralelo
    results = await asyncio.gather(
        _news_then_sentiment(state),
        market_analyst_node(state),
        time_decay_analyst_node(state),
        return_exceptions=True,
    )

    merged: dict = {}
    for r in results:
        if isinstance(r, Exception):
            logger.error("Analyst branch failed: %s", r)
            merged.setdefault("errors", [])
            merged["errors"].append(str(r))
        else:
            # Acumular errors/alerts con listas, sobrescribir el resto
            for k, v in r.items():
                if k in ("errors", "alerts") and isinstance(v, list):
                    merged.setdefault(k, [])
                    merged[k].extend(v)
                else:
                    merged[k] = v

    logger.info("Analysts complete")
    return merged


async def _debate_r1_node(state: AgentState) -> dict:
    """Ronda 1 — Bull y Bear en paralelo (Método Delphi: tesis ciegas).

    Ambos investigadores trabajan sin ver el argumento del otro.
    asyncio.gather garantiza ejecución paralela real.
    """
    logger.info("Debate Round 1 — parallel blind theses")

    results = await asyncio.gather(
        bull_researcher_node(state),
        bear_researcher_node(state),
        return_exceptions=True,
    )

    merged: dict = {"debate_round": state.debate_round + 1}
    for r in results:
        if isinstance(r, Exception):
            logger.error("Researcher R1 failed: %s", r)
            merged.setdefault("errors", [])
            merged["errors"].append(str(r))
        else:
            for k, v in r.items():
                if k in ("errors", "alerts") and isinstance(v, list):
                    merged.setdefault(k, [])
                    merged[k].extend(v)
                else:
                    merged[k] = v

    bull_prob = _extract_prob(merged.get("bull_argument", ""))
    bear_prob = _extract_prob(merged.get("bear_argument", ""))
    logger.info(
        "Round 1 complete — bull=%.2f bear=%.2f debate_round→%d",
        bull_prob or -1, bear_prob or -1, merged["debate_round"],
    )
    return merged


async def _debate_r2_node(state: AgentState) -> dict:
    """Ronda 2 — Cross-examination secuencial.

    Bull ve el argumento Bear y viceversa.
    Secuencial: Bull primero, luego Bear con la respuesta de Bull.
    """
    logger.info("Debate Round 2 — cross-examination (sequential)")

    # Bull lee el argumento Bear de R1
    bull_result = await bull_researcher_node(state)

    # Actualizar state parcial con el nuevo argumento Bull
    from phase1.state import AgentState as _State
    partial = _State(**{**state.model_dump(), **bull_result})

    # Bear lee el argumento Bull actualizado
    bear_result = await bear_researcher_node(partial)

    merged: dict = {"debate_round": state.debate_round + 1}
    for r in (bull_result, bear_result):
        for k, v in r.items():
            if k in ("errors", "alerts") and isinstance(v, list):
                merged.setdefault(k, [])
                merged[k].extend(v)
            else:
                merged[k] = v

    bull_prob = _extract_prob(merged.get("bull_argument", ""))
    bear_prob = _extract_prob(merged.get("bear_argument", ""))
    logger.info(
        "Round 2 complete — bull=%.2f bear=%.2f debate_round→%d",
        bull_prob or -1, bear_prob or -1, merged["debate_round"],
    )
    return merged


# ---------------------------------------------------------------------------
# Nodos simples
# ---------------------------------------------------------------------------

def _gate_decision(state: AgentState) -> str:
    """Post-gatekeeper: debate o abort."""
    if state.gate_passed:
        return "debate"
    return "abort"


async def _abort_node(state: AgentState) -> dict:
    """Genera signal WAIT sin gastar tokens en debate."""
    market = state.market
    urgency = theta_decay_score(market.resolution_date) if market else 0.5

    # Usar el mensaje específico del gatekeeper si está disponible en alerts
    abort_alerts = [a for a in (state.alerts or []) if "ABORT" in a or "abort" in a]
    reasoning = abort_alerts[0] if abort_alerts else "Gatekeeper abort: insufficient urgency or edge potential"

    signal = Signal(
        market_id=market.market_id if market else "unknown",
        no_token_id=market.no_token_id if market else "",
        action="WAIT",
        confidence=0.50,
        estimated_probability=market.current_price_yes if market else 0.50,
        market_probability=market.current_price_yes if market else 0.50,
        regime=state.regime.regime if state.regime else "LATERAL",
        temporal_urgency=urgency,
        reasoning=reasoning,
        alerts=state.alerts,
    )
    logger.info("Gatekeeper abort → WAIT | reason: %s", reasoning)
    return {"signal": signal}


def _should_continue_debate(state: AgentState) -> str:
    """Post-R2: continuar rondas o invocar DA.

    El DA siempre corre después del debate — tanto en consenso sospechoso
    como en disenso real. Es el freno de mano del sistema y no debe saltarse.
    """
    if state.debate_round < DEBATE_ROUNDS_DEFAULT:
        return "continue_debate"

    bull_prob = _extract_prob(state.bull_argument)
    bear_prob = _extract_prob(state.bear_argument)
    if bull_prob is not None and bear_prob is not None:
        logger.info(
            "Debate completo: bull=%.2f bear=%.2f delta=%.3f → invoking DA",
            bull_prob, bear_prob, abs(bull_prob - bear_prob),
        )
    return "invoke_da"


def _extract_prob(argument_json: str) -> float | None:
    """Extrae estimated_probability del JSON de un researcher."""
    try:
        data = json.loads(argument_json)
        return float(data["estimated_probability"])
    except (json.JSONDecodeError, KeyError, TypeError, ValueError):
        return None


# ---------------------------------------------------------------------------
# Grafo — lineal, sin fan-out
# ---------------------------------------------------------------------------

def build_graph() -> StateGraph:
    """Construye y compila el grafo LangGraph de Fase 1.

    Flujo completamente lineal — el paralelismo ocurre dentro de los
    nodos compuestos via asyncio.gather, no a nivel del grafo.
    Esto elimina el problema de nodos ejecutados múltiples veces por
    múltiples edges entrantes en fan-in.

        START → pre_gate → analysts → gatekeeper → debate_r1 → debate_r2
                    ↓                    ↓                          ↓
                  abort               abort             DA (consenso) / trader → END
    """
    graph = StateGraph(AgentState)

    graph.add_node("pre_gate", _pre_gate_node)
    graph.add_node("analysts", _analysts_node)
    graph.add_node("gatekeeper", gatekeeper_node)
    graph.add_node("abort", _abort_node)
    graph.add_node("debate_r1", _debate_r1_node)
    graph.add_node("debate_r2", _debate_r2_node)
    graph.add_node("devil_advocate", devil_advocate_node)
    graph.add_node("trader", trader_node)

    graph.add_edge(START, "pre_gate")
    graph.add_conditional_edges(
        "pre_gate",
        _pre_gate_decision,
        {
            "analysts": "analysts",
            "abort": "abort",
        },
    )
    graph.add_edge("analysts", "gatekeeper")
    graph.add_conditional_edges(
        "gatekeeper",
        _gate_decision,
        {
            "debate": "debate_r1",
            "abort": "abort",
        },
    )
    graph.add_edge("abort", END)
    graph.add_edge("debate_r1", "debate_r2")
    graph.add_conditional_edges(
        "debate_r2",
        _should_continue_debate,
        {
            "continue_debate": "debate_r2",  # rondas extra si DEBATE_ROUNDS > 2
            "invoke_da": "devil_advocate",
        },
    )
    graph.add_edge("devil_advocate", "trader")
    graph.add_edge("trader", END)

    return graph.compile()


# Grafo compilado — singleton
_compiled_graph = None


def get_graph():
    global _compiled_graph
    if _compiled_graph is None:
        _compiled_graph = build_graph()
    return _compiled_graph


async def run_phase1(
    market: Market,
    multipliers: RegimeMultipliers | None = None,
) -> AgentState:
    """Punto de entrada público de Fase 1."""
    cycle_id = str(uuid.uuid4())
    logger.info("Phase 1 start | cycle=%s | market=%s", cycle_id, market.market_id)

    (experiences, guidelines), regime, system_facts, resolution_rules = await asyncio.gather(
        build_rag_context(market),
        detect_regime(multipliers, market_question=market.question),
        fetch_system_facts(market),
        get_market_description(market.market_id),
    )

    initial_state = AgentState(
        market=market,
        cycle_id=cycle_id,
        regime=regime,
        top_experiences=experiences,
        active_guidelines=guidelines,
        system_facts=system_facts,
        resolution_rules=resolution_rules,
    )

    graph = get_graph()
    final_state = await graph.ainvoke(initial_state)

    if final_state.get("signal"):
        logger.info(
            "Phase 1 done | cycle=%s | action=%s | confidence=%.2f | edge=%.3f",
            cycle_id,
            final_state["signal"].action,
            final_state["signal"].confidence,
            final_state["signal"].edge,
        )
    else:
        logger.warning("Phase 1 done with no signal | cycle=%s | errors=%s", cycle_id, final_state.get("errors"))

    return AgentState(**final_state)
