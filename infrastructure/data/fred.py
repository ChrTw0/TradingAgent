"""Cliente para la API pública de FRED (Federal Reserve Economic Data).

Responsabilidad única: fetch de series macroeconómicas históricas.
Free tier: requiere API key gratuita en fred.stlouisfed.org.
Rate limit: 120 req/min — suficiente para nuestro ciclo.

Documentación: https://fred.stlouisfed.org/docs/api/fred/
"""
from __future__ import annotations

import logging
from typing import Any

import aiohttp

from config.settings import settings
from config.constants import (
    FRED_BASE_URL,
    FRED_SERIES_CPI,
    FRED_SERIES_FED_FUNDS,
    FRED_SERIES_UNEMPLOYMENT,
    FRED_OBSERVATION_LIMIT,
)
from utils.retry import async_retry

logger = logging.getLogger(__name__)


def _api_key() -> str:
    key = settings.fred_api_key
    if not key:
        raise RuntimeError(
            "FRED_API_KEY not set — register free at fred.stlouisfed.org"
        )
    return key


@async_retry(max_attempts=3, delay_seconds=2.0)
async def get_series(series_id: str, limit: int = FRED_OBSERVATION_LIMIT) -> list[dict[str, Any]]:
    """Retorna las últimas N observaciones de una serie FRED.

    Args:
        series_id: ID de la serie (ej. 'CPIAUCSL', 'FEDFUNDS').
        limit:     Número de observaciones recientes a retornar.

    Returns:
        Lista de observaciones con keys: date, value.
    """
    async with aiohttp.ClientSession() as session:
        async with session.get(
            f"{FRED_BASE_URL}/series/observations",
            params={
                "series_id": series_id,
                "api_key": _api_key(),
                "file_type": "json",
                "sort_order": "desc",
                "limit": limit,
            },
            timeout=aiohttp.ClientTimeout(total=10),
        ) as resp:
            resp.raise_for_status()
            data = await resp.json()

    observations = data.get("observations", [])
    # Filtrar valores nulos (FRED usa "." para datos faltantes)
    return [o for o in observations if o.get("value") not in (".", None, "")]


async def get_series_batch(series_ids: list[str]) -> dict[str, list[dict[str, Any]]]:
    """Fetch paralelo de múltiples series FRED por ID.

    Args:
        series_ids: Lista de IDs de series FRED (ej. ['CPIAUCSL', 'FEDFUNDS']).

    Returns:
        Dict series_id → lista de observaciones. Series fallidas retornan [].
    """
    import asyncio

    results = await asyncio.gather(
        *[get_series(sid) for sid in series_ids],
        return_exceptions=True,
    )
    return {
        sid: (res if not isinstance(res, Exception) else [])
        for sid, res in zip(series_ids, results)
    }


async def get_macro_snapshot() -> dict[str, list[dict[str, Any]]]:
    """Fetch paralelo de CPI, Fed Funds Rate y Unemployment (snapshot por defecto).

    Returns:
        Dict con keys 'cpi', 'fed_funds', 'unemployment' → lista de observaciones.
    """
    batch = await get_series_batch([FRED_SERIES_CPI, FRED_SERIES_FED_FUNDS, FRED_SERIES_UNEMPLOYMENT])
    return {
        "cpi": batch.get(FRED_SERIES_CPI, []),
        "fed_funds": batch.get(FRED_SERIES_FED_FUNDS, []),
        "unemployment": batch.get(FRED_SERIES_UNEMPLOYMENT, []),
    }


def format_series_summary(observations: list[dict[str, Any]], label: str) -> str:
    """Formatea una serie como string para inyección en prompt."""
    if not observations:
        return f"{label}: no data available"
    latest = observations[0]
    prev = observations[1] if len(observations) > 1 else None

    latest_val = latest.get("value", "?")
    latest_date = latest.get("date", "?")

    if prev:
        prev_val = prev.get("value", "?")
        prev_date = prev.get("date", "?")
        try:
            delta = float(latest_val) - float(prev_val)
            direction = "▲" if delta > 0 else "▼" if delta < 0 else "→"
            return (
                f"{label}: {latest_val} ({latest_date}) "
                f"{direction} from {prev_val} ({prev_date})"
            )
        except (ValueError, TypeError):
            pass

    return f"{label}: {latest_val} ({latest_date})"


def format_macro_snapshot(snapshot: dict[str, list[dict[str, Any]]]) -> str:
    """Formatea el snapshot macro completo como bloque [SYSTEM FACT]."""
    lines = [
        format_series_summary(snapshot.get("cpi", []), "CPI (YoY inflation proxy)"),
        format_series_summary(snapshot.get("fed_funds", []), "Fed Funds Rate"),
        format_series_summary(snapshot.get("unemployment", []), "Unemployment Rate"),
    ]
    return "\n".join(lines)


# Labels legibles para series FRED conocidas
_SERIES_LABELS: dict[str, str] = {
    "CPIAUCSL": "CPI (inflation)",
    "FEDFUNDS": "Fed Funds Rate",
    "UNRATE": "Unemployment Rate",
    "GDP": "Real GDP",
    "T10YIE": "10Y Breakeven Inflation",
    "DGS10": "10Y Treasury Yield",
    "VIXCLS": "VIX Volatility Index",
}


def format_series_batch(batch: dict[str, list[dict[str, Any]]]) -> str:
    """Formatea un batch de series arbitrarias para inyección en prompt."""
    lines = []
    for series_id, observations in batch.items():
        label = _SERIES_LABELS.get(series_id, series_id)
        lines.append(format_series_summary(observations, label))
    return "\n".join(lines)
