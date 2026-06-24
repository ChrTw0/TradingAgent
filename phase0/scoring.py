"""Funciones de scoring puras para Fase 0 — Market Scanner.

Sin I/O, sin side effects. Reciben datos, devuelven scores.
Cada modo implementa su propia lógica de puntuación.
"""
from __future__ import annotations

from config.constants import (
    SCANNER_VOLATILITY_PRICE_LOW,
    SCANNER_VOLATILITY_PRICE_HIGH,
    SCANNER_THETA_PRICE_LOW_MIN,
    SCANNER_THETA_PRICE_LOW_MAX,
    SCANNER_THETA_PRICE_HIGH_MIN,
    SCANNER_THETA_PRICE_HIGH_MAX,
)


def score_volatility(yes_price: float, volume_24h: float, liquidity: float, days_to_resolution: float, spread: float = 0.05) -> float | None:
    """Modo Volatilidad: mercados activos donde el precio refleja incertidumbre real.

    Filtra precios fuera del rango [0.20, 0.80].
    Score = (1 / spread) * log(days + 1) — prioriza spreads bajos (más ejecutable)
    y días razonables. No depende de volume/liquidity (no disponibles en CLOB sampling).

    Returns:
        Score > 0 si el mercado califica, None si debe descartarse.
    """
    import math
    if not (SCANNER_VOLATILITY_PRICE_LOW <= yes_price <= SCANNER_VOLATILITY_PRICE_HIGH):
        return None
    return (1.0 / (spread + 0.001)) * math.log(days_to_resolution + 1)


def score_theta(yes_price: float, liquidity: float, days_to_resolution: float, spread: float = 0.05) -> float | None:
    """Modo Theta: mercados con precio extremo (hopium irracional).

    Filtra precios en rango bajo [0.02, 0.08] o alto [0.92, 0.98].
    Score = (1 / spread) * log(days + 1) — prioriza spreads bajos y días razonables.
    No depende de liquidity (no disponible en CLOB sampling).

    Returns:
        Score > 0 si el mercado califica, None si debe descartarse.
    """
    import math
    in_low = SCANNER_THETA_PRICE_LOW_MIN <= yes_price <= SCANNER_THETA_PRICE_LOW_MAX
    in_high = SCANNER_THETA_PRICE_HIGH_MIN <= yes_price <= SCANNER_THETA_PRICE_HIGH_MAX
    if not (in_low or in_high):
        return None
    return (1.0 / (spread + 0.001)) * math.log(days_to_resolution + 1)
