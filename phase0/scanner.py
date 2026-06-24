"""Fase 0 — Market Scanner.

Orquesta el ciclo completo:
    CLOB sampling markets → filtros duros → scoring → cola SQLite

No contiene lógica de filtrado ni scoring propia.
Delega a: clob_scanner.py (I/O), scoring.py (lógica pura), queue.py (persistencia).
"""
from __future__ import annotations

import logging
from datetime import datetime, UTC

from config.settings import settings
from config.constants import (
    SCANNER_MAX_SPREAD,
    SCANNER_MIN_DAYS,
    SCANNER_MAX_DAYS,
    SCANNER_TOP_N,
)
from infrastructure.market.clob_scanner import fetch_clob_markets, ClobMarketEntry
from phase0.filters import is_tradeable
from phase0.models import MarketCandidate, ScannerMode
from phase0.scoring import score_volatility, score_theta
from phase0.queue import init_queue, push_candidates

logger = logging.getLogger(__name__)


def _days_to_resolution(entry: ClobMarketEntry) -> float | None:
    """Calcula días a resolución desde un ClobMarketEntry."""
    if not entry.resolution_date:
        return None
    delta = entry.resolution_date - datetime.now(UTC)
    return max(0.0, delta.total_seconds() / 86400)


def _score_market(
    mode: ScannerMode,
    yes_price: float,
    volume_24h: float,
    liquidity: float,
    days_to_resolution: float,
    spread: float = 0.05,
) -> float | None:
    """Aplica el scoring correspondiente al modo activo."""
    if mode == ScannerMode.VOLATILITY:
        return score_volatility(yes_price, volume_24h, liquidity, days_to_resolution, spread)
    if mode == ScannerMode.THETA:
        return score_theta(yes_price, liquidity, days_to_resolution, spread)
    return None


def _score_markets_for_mode(
    entries: list[ClobMarketEntry],
    mode: ScannerMode,
) -> tuple[list[tuple[float, MarketCandidate]], dict, dict]:
    """Aplica filtros duros y scoring para un modo específico.

    Responsabilidad única: iterar ClobMarketEntry y devolver candidatos scored.
    No hace I/O ni persiste nada.

    Returns:
        (scored, rejected_counts, reject_detail)
    """
    scored: list[tuple[float, MarketCandidate]] = []
    rejected = {"no_id": 0, "hard_filter": 0, "score_filter": 0, "semantic_filter": 0}
    reject_detail = {"volume": 0, "liquidity": 0, "spread": 0, "days": 0, "price_data": 0, "bracket": 0, "unanalyzable": 0}

    for entry in entries:
        if not entry.token_id_yes or not entry.question:
            rejected["no_id"] += 1
            continue

        days = _days_to_resolution(entry)

        if days is None:
            reject_detail["price_data"] += 1
            rejected["hard_filter"] += 1
            continue
        # volume_24h y liquidity no disponibles en CLOB sampling —
        # accepting_orders=True + rewards activos ya garantizan market makers
        if entry.spread > SCANNER_MAX_SPREAD:
            reject_detail["spread"] += 1
            rejected["hard_filter"] += 1
            continue
        if not (SCANNER_MIN_DAYS <= days <= SCANNER_MAX_DAYS):
            reject_detail["days"] += 1
            rejected["hard_filter"] += 1
            continue

        # Filtro semántico — partition dependence, unanalyzable tags, etc.
        tradeable, reason = is_tradeable(entry.question, entry.tags)
        if not tradeable:
            filter_name = reason.split(":")[0] if reason else "unknown"
            if filter_name in reject_detail:
                reject_detail[filter_name] += 1
            rejected["semantic_filter"] += 1
            logger.debug("Semantic filter | %s | question=%s", reason, entry.question[:60])
            continue

        score = _score_market(mode, entry.yes_price, entry.volume_24h, entry.liquidity, days, entry.spread)
        if score is None:
            rejected["score_filter"] += 1
            continue

        scored.append((score, MarketCandidate(
            market_id=entry.token_id_yes,
            no_token_id=entry.token_id_no,
            question=entry.question,
            yes_price=entry.yes_price,
            volume_24h=entry.volume_24h,
            liquidity=entry.liquidity,
            spread=entry.spread,
            days_to_resolution=days,
            score=score,
            mode=mode,
            tags=entry.tags,
        )))

    scored.sort(key=lambda x: x[0], reverse=True)
    return scored, rejected, reject_detail


async def run_scan(cursor: str = "MA==") -> tuple[list[MarketCandidate], str]:
    """Ejecuta un ciclo de scanning sobre una página del catálogo CLOB.

    En lugar de procesar todos los ~4600 tokens en cada ciclo, avanza página a página.
    El pipeline mantiene el cursor entre ciclos — al llegar a "LTE=" reinicia desde "MA==".

    Modos disponibles (SCANNER_MODE en .env):
      volatility — top N mercados mal valorados (precio 0.20-0.80, alto volumen)
      theta      — top N mercados con prima irracional (precio 0.02-0.08 o 0.92-0.98)
      both       — top N/2 volatility + top N/2 theta, deduplica por market_id

    Args:
        cursor: Cursor de paginación CLOB. "MA==" = primera página.

    Returns:
        (candidates, next_cursor) — next_cursor para el siguiente ciclo.
    """
    init_queue()

    mode = ScannerMode(settings.scanner_mode or ScannerMode.VOLATILITY.value)
    logger.info("Scanner started | mode=%s | cursor=%s", mode.value, cursor)

    raw_markets, next_cursor = await fetch_clob_markets(cursor)
    logger.info("Fetched %d markets from CLOB sampling | next_cursor=%s", len(raw_markets), next_cursor)

    if mode == ScannerMode.BOTH:
        slot = max(1, SCANNER_TOP_N // 2)

        vol_scored, vol_rejected, vol_detail = _score_markets_for_mode(raw_markets, ScannerMode.VOLATILITY)
        theta_scored, theta_rejected, theta_detail = _score_markets_for_mode(raw_markets, ScannerMode.THETA)

        seen: set[str] = set()
        top_candidates: list[MarketCandidate] = []
        for _, c in vol_scored[:slot]:
            if c.market_id not in seen:
                seen.add(c.market_id)
                top_candidates.append(c)
        for _, c in theta_scored[:slot]:
            if c.market_id not in seen:
                seen.add(c.market_id)
                top_candidates.append(c)

        logger.info(
            "Scanner done (both) | volatility=%d eligible | theta=%d eligible | top=%d | combined=%d",
            len(vol_scored), len(theta_scored), slot, len(top_candidates),
        )
    else:
        scored, rejected, reject_detail = _score_markets_for_mode(raw_markets, mode)
        top_candidates = [c for _, c in scored[:SCANNER_TOP_N]]
        logger.info(
            "Scanner done | eligible=%d | top=%d",
            len(scored), len(top_candidates),
        )
        logger.info(
            "Rejection breakdown — no_id=%d | hard_filter=%d (spread=%d days=%d price_data=%d) | semantic_filter=%d (bracket=%d unanalyzable=%d) | score_filter=%d",
            rejected["no_id"], rejected["hard_filter"],
            reject_detail["spread"], reject_detail["days"], reject_detail["price_data"],
            rejected["semantic_filter"], reject_detail["bracket"], reject_detail["unanalyzable"],
            rejected["score_filter"],
        )

    pushed = push_candidates(top_candidates)
    logger.info("Queue: pushed %d candidates", pushed)
    return top_candidates, next_cursor
