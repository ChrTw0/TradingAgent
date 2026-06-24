from __future__ import annotations

import logging
import time

import aiohttp

from config.settings import settings
from utils.retry import async_retry

logger = logging.getLogger(__name__)

_COINGECKO_BASE_URL = "https://api.coingecko.com/api/v3"  # URL pública, no es secreto
_MACRO_ASSETS = {
    "bitcoin": "BTC",
    "ethereum": "ETH",
    "solana": "SOL",
}

# Cache en memoria para evitar 429 — válido por 60s
_macro_prices_cache: dict[str, float] = {}
_macro_prices_cache_ts: float = 0.0
_chart_cache: dict[str, tuple[list[float], float]] = {}  # coin_id -> (prices, timestamp)
_MACRO_CACHE_TTL = 60.0   # segundos
_CHART_CACHE_TTL = 300.0  # 5 minutos — chart histórico cambia poco


@async_retry(max_attempts=4, delay_seconds=10.0)
async def get_macro_prices() -> dict[str, float]:
    """Obtiene precios BTC/ETH/SOL para contexto macro del Analista.

    Free tier: 30 calls/min. Cache de 60s para evitar 429 al procesar
    múltiples mercados en secuencia.
    """
    global _macro_prices_cache, _macro_prices_cache_ts

    # Retornar cache si está fresco
    if _macro_prices_cache and (time.monotonic() - _macro_prices_cache_ts) < _MACRO_CACHE_TTL:
        logger.debug("get_macro_prices: cache hit (%.0fs old)", time.monotonic() - _macro_prices_cache_ts)
        return _macro_prices_cache

    ids = ",".join(_MACRO_ASSETS.keys())
    params = {"ids": ids, "vs_currencies": "usd"}
    headers = {}

    if settings.coingecko_api_key:
        headers["x-cg-demo-api-key"] = settings.coingecko_api_key

    async with aiohttp.ClientSession() as session:
        async with session.get(
            f"{_COINGECKO_BASE_URL}/simple/price",
            params=params,
            headers=headers,
            timeout=aiohttp.ClientTimeout(total=10),
        ) as resp:
            resp.raise_for_status()
            data = await resp.json()

    result = {
        symbol: data[coin_id]["usd"]
        for coin_id, symbol in _MACRO_ASSETS.items()
        if coin_id in data
    }
    _macro_prices_cache = result
    _macro_prices_cache_ts = time.monotonic()
    return result


@async_retry(max_attempts=4, delay_seconds=10.0)
async def get_market_chart(coin_id: str, days: int = 20) -> list[float]:
    """Retorna precios de cierre diarios para calcular retorno y volatilidad.

    Usado por el Detector de Régimen (Fase 1).
    Cache de 5 minutos para evitar 429 al procesar múltiples mercados crypto.
    """
    cache_key = f"{coin_id}:{days}"
    cached = _chart_cache.get(cache_key)
    if cached:
        prices, ts = cached
        if (time.monotonic() - ts) < _CHART_CACHE_TTL:
            logger.debug("get_market_chart: cache hit for %s", coin_id)
            return prices

    params = {"vs_currency": "usd", "days": days, "interval": "daily"}
    headers = {}
    if settings.coingecko_api_key:
        headers["x-cg-demo-api-key"] = settings.coingecko_api_key

    async with aiohttp.ClientSession() as session:
        async with session.get(
            f"{_COINGECKO_BASE_URL}/coins/{coin_id}/market_chart",
            params=params,
            headers=headers,
            timeout=aiohttp.ClientTimeout(total=10),
        ) as resp:
            resp.raise_for_status()
            data = await resp.json()

    prices = [p[1] for p in data.get("prices", [])]
    _chart_cache[cache_key] = (prices, time.monotonic())
    return prices
