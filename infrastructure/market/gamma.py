"""Cliente para la Gamma API pública de Polymarket.

Responsabilidad única: fetch de mercados activos con sus metadatos.
Sin lógica de filtrado ni scoring — eso pertenece a phase0.
"""
from __future__ import annotations

import logging
from datetime import datetime, UTC
from typing import Any

import httpx

from config.settings import settings
from config.constants import POLYMARKET_CHAIN_ID
from utils.retry import async_retry

logger = logging.getLogger(__name__)

_DEFAULT_GAMMA_URL = "https://gamma-api.polymarket.com"
_MARKETS_ENDPOINT = "/markets"
_EVENTS_ENDPOINT = "/events"
_FETCH_LIMIT = 500          # máximo de mercados a traer por request


def _gamma_url() -> str:
    return (settings.polymarket_gamma_url or _DEFAULT_GAMMA_URL).rstrip("/")


@async_retry(max_attempts=3, delay_seconds=2.0)
async def fetch_active_markets() -> list[dict[str, Any]]:
    """Retorna mercados activos desde la Gamma API con tags del evento padre.

    Usa /events (no /markets) porque los tags están en el evento, no en el market.
    Hace dos requests en paralelo:
    - Ordenados por endDate ASC (los que resuelven primero)
    - Ordenados por volume24hr DESC (los más activos)
    Combina y deduplica para maximizar cobertura de oportunidades cortas.

    Cada market retornado tiene un campo "_event_tags" con los tags del evento padre
    en formato lista de strings (ej. ["Sports", "Soccer", "Champions League"]).
    """
    import asyncio

    url = f"{_gamma_url()}{_EVENTS_ENDPOINT}"
    base_params = {"active": "true", "closed": "false", "limit": _FETCH_LIMIT}

    async def _fetch_events(params: dict) -> list[dict[str, Any]]:
        async with httpx.AsyncClient(timeout=15.0) as client:
            response = await client.get(url, params=params)
            response.raise_for_status()
            data = response.json()
        events = data if isinstance(data, list) else data.get("data", [])
        # Aplanar eventos → sub-markets, inyectando tags del evento padre
        markets: list[dict[str, Any]] = []
        for event in events:
            tag_labels = [
                t["label"] for t in (event.get("tags") or [])
                if isinstance(t, dict) and t.get("label")
            ]
            for market in event.get("markets", []):
                market["_event_tags"] = tag_labels
                markets.append(market)
        return markets

    by_date, by_volume = await asyncio.gather(
        _fetch_events({**base_params, "order": "endDate", "ascending": "true"}),
        _fetch_events({**base_params, "order": "volume24hr", "ascending": "false"}),
    )

    # Deduplicar por id manteniendo orden (primero los de fecha cercana)
    seen: set[str] = set()
    markets: list[dict[str, Any]] = []
    for m in by_date + by_volume:
        mid = m.get("id", "")
        if mid and mid not in seen:
            seen.add(mid)
            markets.append(m)

    logger.info("Gamma API: fetched %d unique active markets via /events (date+volume)", len(markets))
    return markets


def parse_resolution_date(market: dict[str, Any]) -> datetime | None:
    """Extrae y parsea la fecha de resolución de un market dict."""
    raw = market.get("endDate") or market.get("end_date_iso")
    if not raw:
        return None
    try:
        # Gamma API devuelve ISO 8601
        return datetime.fromisoformat(raw.replace("Z", "+00:00"))
    except (ValueError, AttributeError):
        return None


def parse_yes_price(market: dict[str, Any]) -> float | None:
    """Extrae el precio YES del campo outcomePrices o bestBid/bestAsk."""
    # Preferir bestBid/bestAsk si están disponibles (más preciso)
    best_bid = market.get("bestBid")
    best_ask = market.get("bestAsk")
    if best_bid is not None and best_ask is not None:
        try:
            return (float(best_bid) + float(best_ask)) / 2
        except (ValueError, TypeError):
            pass
    # Fallback a outcomePrices
    prices_raw = market.get("outcomePrices")
    if not prices_raw:
        return None
    try:
        if isinstance(prices_raw, str):
            import json
            prices = json.loads(prices_raw)
        else:
            prices = prices_raw
        return float(prices[0])
    except (IndexError, ValueError, TypeError):
        return None


def parse_clob_token_id(market: dict[str, Any]) -> str:
    """Extrae el token ID del contrato YES para interactuar con el CLOB."""
    raw = market.get("clobTokenIds")
    if not raw:
        return market.get("id", "")
    try:
        if isinstance(raw, str):
            import json
            ids = json.loads(raw)
        else:
            ids = raw
        return str(ids[0]) if ids else market.get("id", "")
    except (IndexError, ValueError, TypeError):
        return market.get("id", "")


def parse_tags(market: dict[str, Any]) -> list[str]:
    """Extrae los tags del mercado (ej. ['Sports', 'Soccer', 'Champions League']).

    Prioridad:
    1. _event_tags — lista de strings inyectada por fetch_active_markets() desde /events
    2. tags/categories — campo directo (lista de strings o lista de objetos {label:...})
    """
    # Fuente primaria: tags inyectados desde el evento padre
    event_tags = market.get("_event_tags")
    if event_tags and isinstance(event_tags, list):
        return [str(t) for t in event_tags if t]

    # Fallback: campo directo (compatibilidad con datos de tests o fuentes alternativas)
    raw = market.get("tags") or market.get("categories") or []
    if isinstance(raw, list):
        result = []
        for t in raw:
            if isinstance(t, dict):
                label = t.get("label")
                if label:
                    result.append(str(label))
            elif t:
                result.append(str(t))
        return result
    if isinstance(raw, str):
        import json as _json
        try:
            parsed = _json.loads(raw)
            return [str(t) for t in parsed if t]
        except (ValueError, TypeError):
            return [raw] if raw else []
    return []


async def get_market_description(token_id: str) -> str:
    """Retorna el campo description de un mercado desde la Gamma API.

    El campo description contiene las normas de resolución del contrato
    (geografía exacta, fuentes, condiciones técnicas). Se usa para inyectar
    contexto de resolución en los agentes analistas antes del razonamiento.

    Args:
        token_id: token_id_YES del mercado (condition_id).

    Returns:
        Texto de resolución, o "" si no está disponible o la llamada falla.
    """
    url = f"{_gamma_url()}{_MARKETS_ENDPOINT}"
    try:
        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.get(url, params={"clob_token_ids": token_id})
            response.raise_for_status()
            data = response.json()
        markets = data if isinstance(data, list) else []
        if not markets:
            return ""
        description = (markets[0].get("description") or "").strip()
        if description:
            logger.debug("Gamma description fetched | token=%s | chars=%d", token_id[:12], len(description))
        return description
    except Exception as e:
        logger.warning("Could not fetch Gamma description for token=%s: %s", token_id[:12], e)
        return ""


def parse_spread(market: dict[str, Any]) -> float:
    """Extrae el spread real del order book."""
    # Gamma API ya calcula el spread directamente
    spread = market.get("spread")
    if spread is not None:
        try:
            return float(spread)
        except (ValueError, TypeError):
            pass
    # Fallback: calcular desde bestBid/bestAsk
    best_bid = market.get("bestBid")
    best_ask = market.get("bestAsk")
    if best_bid is not None and best_ask is not None:
        try:
            return float(best_ask) - float(best_bid)
        except (ValueError, TypeError):
            pass
    return 0.0
