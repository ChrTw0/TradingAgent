from __future__ import annotations

import logging

from config.constants import (
    MAX_SPREAD_PCT,
    MIN_EDGE,
    MAX_FEE_RATIO,
    MIN_TRADE_SIZE_USDC,
    MIN_TOKEN_PRICE,
    MAX_POSITION_PCT,
    BOUNDARY_VOL_THRESHOLD,
    LONGSHOT_CRITICAL_HOURS,
    LONGSHOT_MIN_CONFIDENCE,
    MIN_EXPECTED_PROFIT_USDC,
)
from core.models.signal import Signal
from core.models.market import Market
from core.exceptions import (
    SpreadTooWideError,
    InsufficientEdgeError,
    FeesTooHighError,
    SizingBelowMinimumError,
    PreTradeValidationError,
)
from phase2.position import token_price as get_token_price, boundary_vol_scale

logger = logging.getLogger(__name__)


def validate(
    signal: Signal,
    market: Market,
    portfolio_usdc: float,
    current_exposure_usdc: float,
    proposed_sizing_usdc: float,
    estimated_fees: float,
    estimated_profit: float,
) -> None:
    """Valida las 6 condiciones pre-trade antes de ejecutar.

    Lanza una excepción específica si alguna condición falla.
    Si todas pasan, retorna None silenciosamente.

    Args:
        signal:                 Señal producida por Fase 1.
        market:                 Datos actuales del mercado.
        portfolio_usdc:         Capital total del portafolio.
        current_exposure_usdc:  Exposición total actual en posiciones abiertas.
        proposed_sizing_usdc:   Tamaño propuesto por el motor Kelly.
        estimated_fees:         Fees estimados para este trade.
        estimated_profit:       Profit bruto estimado si el trade gana.
    """
    # 1. Spread bid-ask dentro del umbral (proxy de liquidez en CLOB sampling)
    # El spread viene del scanner (get_prices) — depth del order book no está disponible
    # en sampling markets. Spread ≤ MAX_SPREAD_PCT garantiza market makers activos.
    if market.spread > MAX_SPREAD_PCT:
        raise SpreadTooWideError(
            f"Spread {market.spread:.3f} > maximum {MAX_SPREAD_PCT}"
        )

    # 2. Precio mínimo del token — Bürgi et al. (2025): tokens <10¢ pierden >60% en promedio
    token_p = get_token_price(signal)
    if token_p < MIN_TOKEN_PRICE:
        raise PreTradeValidationError(
            f"Token price {token_p:.3f} < minimum {MIN_TOKEN_PRICE} — longshot bias (Bürgi 2025)"
        )

    # 3. Edge positivo suficiente
    if signal.edge < MIN_EDGE:
        raise InsufficientEdgeError(
            f"Edge {signal.edge:.3f} < minimum {MIN_EDGE}"
        )

    # 4. Sin alerta de manipulación activa
    manipulation_alerts = [a for a in signal.alerts if "manipul" in a.lower()]
    if manipulation_alerts:
        raise PreTradeValidationError(
            f"Manipulation alert active: {manipulation_alerts[0]}"
        )

    # 5. Sizing mínimo rentable después de fees
    if proposed_sizing_usdc < MIN_TRADE_SIZE_USDC:
        raise SizingBelowMinimumError(
            f"Sizing {proposed_sizing_usdc:.2f} USDC < minimum {MIN_TRADE_SIZE_USDC} USDC"
        )

    # 6. Límite de exposición por mercado no superado
    # En portfolio pequeño, el cap porcentual puede quedar por debajo del mínimo de Polymarket.
    # Usamos max(cap_pct, MIN_TRADE_SIZE_USDC) para no bloquear trades válidos en fase inicial.
    # TODO (producción): eliminar el max() y dejar solo portfolio_usdc * MAX_POSITION_PCT
    max_position = max(portfolio_usdc * MAX_POSITION_PCT, MIN_TRADE_SIZE_USDC)
    if proposed_sizing_usdc > max_position:
        raise PreTradeValidationError(
            f"Position size {proposed_sizing_usdc:.2f} exceeds max {max_position:.2f} USDC ({MAX_POSITION_PCT:.0%} of portfolio)"
        )

    # 7. Fees no superan el ratio máximo del profit esperado
    if estimated_profit > 0 and estimated_fees / estimated_profit > MAX_FEE_RATIO:
        raise FeesTooHighError(
            f"Fee ratio {estimated_fees / estimated_profit:.2%} > maximum {MAX_FEE_RATIO:.0%}"
        )

    # 8. Longshot boundary + tiempo crítico (Bürgi 2025 + Dalen 2025)
    # Sub-10¢ en ventana < 7 días: takers pierden 60%+ en Kalshi/Polymarket.
    # Solo se permite si la confianza es muy alta (≥ LONGSHOT_MIN_CONFIDENCE).
    hours_to_resolution = market.days_to_resolution * 24
    vol_scale = boundary_vol_scale(token_p)
    if vol_scale < BOUNDARY_VOL_THRESHOLD and hours_to_resolution < LONGSHOT_CRITICAL_HOURS:
        if signal.confidence < LONGSHOT_MIN_CONFIDENCE:
            raise PreTradeValidationError(
                f"Longshot boundary S'={vol_scale:.4f} (p={token_p:.3f}) "
                f"con {hours_to_resolution:.1f}h restantes — "
                f"confidence={signal.confidence:.2f} < {LONGSHOT_MIN_CONFIDENCE} requerida"
            )

    # 9. Profit mínimo al Kelly exit (Meister 2024)
    # Si el profit esperado cuando el edge se agota no cubre el mínimo, la apuesta
    # no justifica inmovilizar capital (Maresca 2026).
    # Kelly exit price = est_prob si YES, 1 - est_prob si NO.
    kelly_exit_p = signal.estimated_probability if signal.action == "YES" else 1.0 - signal.estimated_probability
    contracts = proposed_sizing_usdc / token_p if token_p > 0 else 0.0
    exp_profit_at_exit = (kelly_exit_p - token_p) * contracts - estimated_fees
    if exp_profit_at_exit < MIN_EXPECTED_PROFIT_USDC:
        raise PreTradeValidationError(
            f"Profit esperado al Kelly exit={exp_profit_at_exit:.2f} USDC "
            f"< mínimo={MIN_EXPECTED_PROFIT_USDC} USDC "
            f"(kelly_exit={kelly_exit_p:.3f} entry={token_p:.3f} contracts={contracts:.2f})"
        )

    logger.info(
        "Pre-trade validation passed | market=%s | edge=%.3f | sizing=%.2f USDC | "
        "S'=%.4f h=%.1f exp_profit=%.2f",
        signal.market_id, signal.edge, proposed_sizing_usdc,
        vol_scale, hours_to_resolution, exp_profit_at_exit,
    )
