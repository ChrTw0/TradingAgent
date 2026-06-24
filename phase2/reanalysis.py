"""Re-análisis activo de posiciones abiertas.

Corre solo News Analyst + Trader (sin debate completo) para re-estimar
la probabilidad de un mercado con posición abierta.

Literura:
- Tsang (2026) arXiv:2603.03152 — price discovery en Polymarket: ventana corta post-news
- Hsieh (2018) arXiv:1801.06737 — Kelly optimal frequency: event-driven > calendar-based
- Schoenebeck (2020) arXiv:2011.03645 — ventana de arbitrage corta en prediction markets
- Le (2026) arXiv:2602.19520 — frecuencia fallback adaptativa según horizonte temporal

SRP: este módulo solo hace re-análisis. Efectos (vender, notificar) son responsabilidad
del pipeline via callbacks.
"""
from __future__ import annotations

import logging
from dataclasses import dataclass

from core.models.trade import Trade
from core.models.market import Market
from core.models.signal import Signal
from phase1.state import AgentState
from phase1.agents.news_analyst import news_analyst_node
from phase1.agents.trader import trader_node
from phase1.regime.detector import detect_regime
from phase1.domain.enricher import fetch_system_facts
from infrastructure.market.gamma import get_market_description

logger = logging.getLogger(__name__)


@dataclass
class ReanalysisResult:
    """Resultado de un re-análisis de posición abierta."""
    old_prob: float           # estimated_probability del trade original
    new_prob: float           # nueva estimated_probability
    delta_pp: float           # |new_prob - old_prob| en puntos porcentuales
    new_signal: Signal        # señal completa del trader (action, confidence, reasoning)
    trigger_reason: str       # descripción del trigger que disparó el re-análisis


async def run_reanalysis(trade: Trade, market: Market, trigger_reason: str) -> ReanalysisResult:
    """Re-corre News Analyst + Trader para re-estimar la probabilidad de un mercado.

    No corre el grafo LangGraph completo — solo los 2 nodos necesarios para
    obtener nueva información sin gastar tokens en debate. Latencia ~15-30s
    vs ~45s del pipeline completo.

    Args:
        trade:          Trade abierto con estimated_probability base.
        market:         Market con pregunta, tags, resolution_date.
        trigger_reason: Descripción del trigger (para logging y notificación).

    Returns:
        ReanalysisResult con probabilidades y señal nueva.
    """
    logger.info(
        "Reanalysis start | trade=%s | market=%s | trigger=%s",
        trade.trade_id[:8], market.market_id[:12], trigger_reason,
    )

    # Contexto mínimo para los agentes — sin RAG ni debate, solo hechos frescos
    regime, system_facts, resolution_rules = await _fetch_reanalysis_context(market)

    state = AgentState(
        market=market,
        cycle_id=f"reanalysis_{trade.trade_id[:8]}",
        regime=regime,
        system_facts=system_facts,
        resolution_rules=resolution_rules,
    )

    # Step 1: News Analyst — busca noticias frescas
    news_result = await news_analyst_node(state)
    if "errors" in news_result:
        logger.warning("Reanalysis news_analyst errors: %s", news_result["errors"])

    # Construir state con el news_summary para el Trader
    state_with_news = AgentState(**{**state.model_dump(), **news_result})

    # Step 2: Trader — re-estima probabilidad con la nueva información
    trader_result = await trader_node(state_with_news)
    if "errors" in trader_result:
        logger.error("Reanalysis trader errors: %s", trader_result["errors"])

    new_signal: Signal | None = trader_result.get("signal")
    if new_signal is None:
        # Fallback: si el trader falla, devolvemos sin cambio
        logger.error("Reanalysis trader returned no signal | trade=%s", trade.trade_id[:8])
        old_prob = trade.estimated_probability or 0.5
        return ReanalysisResult(
            old_prob=old_prob,
            new_prob=old_prob,
            delta_pp=0.0,
            new_signal=Signal(
                market_id=market.market_id,
                no_token_id=market.no_token_id,
                action="WAIT",
                confidence=0.5,
                estimated_probability=old_prob,
                market_probability=market.current_price_yes,
                regime="LATERAL",
                temporal_urgency=0.5,
                reasoning="Reanalysis trader failed — no signal",
            ),
            trigger_reason=trigger_reason,
        )

    old_prob = trade.estimated_probability or 0.5
    new_prob = new_signal.estimated_probability
    delta_pp = abs(new_prob - old_prob)

    logger.info(
        "Reanalysis done | trade=%s | old_prob=%.2f | new_prob=%.2f | delta=%.1fpp | action=%s",
        trade.trade_id[:8], old_prob, new_prob, delta_pp * 100, new_signal.action,
    )

    return ReanalysisResult(
        old_prob=old_prob,
        new_prob=new_prob,
        delta_pp=delta_pp,
        new_signal=new_signal,
        trigger_reason=trigger_reason,
    )


async def _fetch_reanalysis_context(market: Market):
    """Obtiene régimen, system_facts y resolution_rules en paralelo."""
    import asyncio
    return await asyncio.gather(
        detect_regime(market_question=market.question),
        fetch_system_facts(market),
        get_market_description(market.market_id),
    )
