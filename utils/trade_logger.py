"""Logging de ciclos completos a JSON para debug post-mortem.

Guarda un archivo JSON por ciclo en output/cycles/{cycle_id}.json con:
- Señal completa de Fase 1
- Sizing Kelly
- Respuesta cruda de place_limit_order
- Timestamps y errores si los hay
"""
from __future__ import annotations

import json
import logging
import os
from datetime import datetime, UTC
from pathlib import Path

logger = logging.getLogger(__name__)

OUTPUT_DIR = Path("output/cycles")


def _ensure_dir() -> None:
    OUTPUT_DIR.mkdir(parents=True, exist_ok=True)


def log_cycle_json(
    cycle_id: str,
    market_id: str,
    question: str,
    phase1_state,
    sizing,
    order_response: dict | None = None,
    abort_reason: str | None = None,
) -> None:
    """Escribe el log completo de un ciclo en output/cycles/{cycle_id}.json."""
    _ensure_dir()

    signal = phase1_state.signal
    regime = phase1_state.regime

    payload = {
        "cycle_id": cycle_id,
        "timestamp": datetime.now(UTC).isoformat(),
        "market_id": market_id,
        "question": question,
        "phase1": {
            "signal": {
                "action": signal.action if signal else None,
                "estimated_probability": signal.estimated_probability if signal else None,
                "market_probability": signal.market_probability if signal else None,
                "confidence": signal.confidence if signal else None,
                "edge": signal.edge if signal else None,
                "temporal_urgency": signal.temporal_urgency if signal else None,
                "reasoning": signal.reasoning if signal else None,
            },
            "regime": {
                "regime": regime.regime if regime else None,
                "multiplier": regime.multiplier if regime else None,
            },
            "system_facts": phase1_state.system_facts,
            "news_summary": phase1_state.news_summary,
            "sentiment_summary": phase1_state.sentiment_summary,
            "bull_argument": phase1_state.bull_argument,
            "bear_argument": phase1_state.bear_argument,
            "devil_critique": phase1_state.devil_critique,
        },
        "sizing": {
            "kelly_f_raw": sizing.kelly_f_raw if sizing else None,
            "kelly_f_adjusted": sizing.kelly_f_adjusted if sizing else None,
            "sizing_usdc": sizing.sizing_usdc if sizing else None,
            "estimated_fees": sizing.estimated_fees if sizing else None,
            "estimated_profit": sizing.estimated_profit if sizing else None,
            "abort": sizing.abort if sizing else None,
            "abort_reason": sizing.abort_reason if sizing else None,
        },
        "order_response": order_response,
        "abort_reason": abort_reason,
    }

    path = OUTPUT_DIR / f"{cycle_id}.json"
    try:
        with open(path, "w", encoding="utf-8") as f:
            json.dump(payload, f, indent=2, ensure_ascii=False, default=str)
        logger.info("Cycle log saved: %s", path)
    except Exception as e:
        logger.warning("Could not save cycle log: %s", e)
