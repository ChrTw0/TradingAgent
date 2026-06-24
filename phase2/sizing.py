from __future__ import annotations

import logging
from dataclasses import dataclass

from config.constants import (
    KELLY_CONFIDENCE_THRESHOLD,
    KELLY_CONFIDENCE_HALF_MULTIPLIER,
    KELLY_URGENCY_THRESHOLD,
    KELLY_URGENCY_MULTIPLIER,
    MAX_POSITION_PCT,
    MAX_POSITION_USDC,
    MIN_TRADE_SIZE_USDC,
)
from core.models.signal import Signal
from core.models.regime import RegimeState
from phase2.position import token_price, token_prob, kelly_fraction

logger = logging.getLogger(__name__)


@dataclass
class SizingResult:
    kelly_f_raw: float          # Kelly fracción antes de ajustes
    kelly_f_adjusted: float     # Kelly fracción final tras todos los ajustes
    sizing_usdc: float          # Monto en USDC a apostar
    estimated_fees: float       # Fees estimados
    estimated_profit: float     # Profit bruto si gana
    abort: bool = False         # True si el sizing es demasiado pequeño
    abort_reason: str = ""


def compute_sizing(
    signal: Signal,
    regime: RegimeState,
    portfolio_usdc: float,
    fee_rate: float,
) -> SizingResult:
    """Calcula el tamaño óptimo de posición con Kelly ajustado.

    Ajustes aplicados en orden:
    1. Kelly base (fórmula estándar para mercado binario)
    2. Multiplicador de régimen (FINSABER: BULL/LATERAL/BEAR)
    3. Ajuste por confianza del agente
    4. Ajuste por urgencia temporal (theta decay)
    5. Cap máximo por portafolio

    Args:
        signal:         Señal de Fase 1 con probabilidad y confianza.
        regime:         Régimen detectado con su multiplicador Kelly.
        portfolio_usdc: Capital total disponible.
        fee_rate:       Tasa de fee del mercado (ej: 0.02 para 2%).

    Returns:
        SizingResult con el monto final y métricas asociadas.
    """
    price = token_price(signal)
    p = token_prob(signal)

    if price <= 0 or price >= 1:
        return SizingResult(0, 0, 0, 0, 0, abort=True, abort_reason="Invalid market price")

    # 1. Kelly base — Meister (2024) arXiv:2412.14144
    # f* = (Q-P)/(1+Q) donde P=log-odds mercado, Q=log-odds creencia
    # Correcto para contratos binarios [0,1] (vs fórmula deportiva (b*p-q)/b)
    kelly_f_raw = kelly_fraction(price, p)
    if kelly_f_raw <= 0:
        return SizingResult(kelly_f_raw, 0, 0, 0, 0, abort=True, abort_reason="Negative Kelly — no edge")

    # 2. Multiplicador de régimen
    kelly_f = kelly_f_raw * regime.multiplier

    # 3. Ajuste por confianza
    if signal.confidence < KELLY_CONFIDENCE_THRESHOLD:
        kelly_f *= KELLY_CONFIDENCE_HALF_MULTIPLIER

    # 4. Ajuste por urgencia temporal
    if signal.temporal_urgency < KELLY_URGENCY_THRESHOLD:
        kelly_f *= KELLY_URGENCY_MULTIPLIER

    # 5. Cap máximo — porcentual primero, luego cap absoluto
    # El cap porcentual preserva los multiplicadores de régimen/confianza/urgencia.
    # El cap absoluto protege en fase inicial cuando el portfolio crece.
    sizing_usdc = min(portfolio_usdc * kelly_f, portfolio_usdc * MAX_POSITION_PCT, MAX_POSITION_USDC)

    # Estimación de fees y profit
    # Polymarket fee = fee_rate * sizing_usdc * (1 - price) — fee sobre el profit bruto
    # No usar * 100 (eso es la fórmula de Kalshi en centavos, no Polymarket en USDC)
    contracts = sizing_usdc / price
    estimated_fees = fee_rate * sizing_usdc * (1 - price)
    estimated_profit = sizing_usdc * (1.0 / price - 1) if signal.action != "WAIT" else 0.0

    if sizing_usdc < MIN_TRADE_SIZE_USDC:
        # TODO (producción): eliminar este forzado y dejar el abort.
        # Con portfolio pequeño (<50 USDC), Kelly frecuentemente cae por debajo del mínimo
        # de Polymarket (5 USDC). Forzamos al mínimo si hay edge — asumimos que vale la pena
        # entrar aunque Kelly diga apostar menos.
        # En producción (portfolio >100 USDC), Kelly dará montos mayores solos y
        # forzar sería contraproducente (apostar más de lo óptimo).
        logger.warning(
            "Sizing %.2f USDC below minimum — forcing to MIN_TRADE_SIZE_USDC=%.2f (small portfolio mode)",
            sizing_usdc, MIN_TRADE_SIZE_USDC,
        )
        sizing_usdc = MIN_TRADE_SIZE_USDC
        contracts = sizing_usdc / price
        estimated_fees = fee_rate * sizing_usdc * (1 - price)
        estimated_profit = sizing_usdc * (1.0 / price - 1) if signal.action != "WAIT" else 0.0

    logger.info(
        "Sizing | kelly_raw=%.3f kelly_adj=%.3f size=%.2f USDC fees=%.2f profit=%.2f",
        kelly_f_raw, kelly_f, sizing_usdc, estimated_fees, estimated_profit,
    )

    return SizingResult(
        kelly_f_raw=kelly_f_raw,
        kelly_f_adjusted=kelly_f,
        sizing_usdc=sizing_usdc,
        estimated_fees=estimated_fees,
        estimated_profit=estimated_profit,
    )
