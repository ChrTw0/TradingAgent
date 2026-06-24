from __future__ import annotations

import logging
import statistics

from core.models.regime import RegimeState, RegimeMultipliers
from core.enums import MarketRegime
from config.constants import (
    REGIME_RETURN_WINDOW,
    REGIME_REFERENCE_ASSET,
    REGIME_BULL_RETURN_THRESHOLD,
    REGIME_BEAR_RETURN_THRESHOLD,
    REGIME_HIGH_VOL_THRESHOLD,
    REGIME_CRYPTO_KEYWORDS,
)
from infrastructure.market.coingecko import get_market_chart

logger = logging.getLogger(__name__)


def _is_crypto_market(question: str) -> bool:
    """Determina si un mercado es de crypto basándose en su pregunta."""
    q = question.lower()
    return any(kw in q for kw in REGIME_CRYPTO_KEYWORDS)


async def detect_regime(
    multipliers: RegimeMultipliers | None = None,
    market_question: str = "",
) -> RegimeState:
    """Detecta el régimen de mercado actual usando datos macro de CoinGecko.

    Solo aplica régimen crypto (BTC) si el mercado es de crypto.
    Para cualquier otro asset class devuelve LATERAL (multiplier neutro).

    Señales usadas (FINSABER arXiv:2505.07078):
    - Retorno 20 días del activo de referencia
    - Volatilidad 20 días (desviación estándar de retornos diarios)
    - Precio actual vs SMA20

    Args:
        multipliers:      Multiplicadores Kelly configurados.
        market_question:  Pregunta del mercado para detectar asset class.

    Returns:
        RegimeState con régimen detectado y multiplicador Kelly correspondiente.
    """
    if multipliers is None:
        multipliers = RegimeMultipliers()

    # Mercados no-crypto → régimen LATERAL por defecto (no contaminar con señal BTC)
    if market_question and not _is_crypto_market(market_question):
        logger.info(
            "Regime: LATERAL (non-crypto market — BTC regime not applicable) | question=%s",
            market_question[:60],
        )
        return _build_state(
            MarketRegime.LATERAL, multipliers,
            notes="Non-crypto market: regime defaulted to LATERAL",
        )

    try:
        prices = await get_market_chart(REGIME_REFERENCE_ASSET, days=REGIME_RETURN_WINDOW + 1)

        if len(prices) < 2:
            logger.warning("Insufficient price data for regime detection — defaulting to LATERAL")
            return _build_state(MarketRegime.LATERAL, multipliers)

        return_20d = (prices[-1] - prices[0]) / prices[0]

        daily_returns = [(prices[i] - prices[i - 1]) / prices[i - 1] for i in range(1, len(prices))]
        volatility_20d = statistics.stdev(daily_returns) if len(daily_returns) > 1 else 0.0

        sma20 = statistics.mean(prices)
        price_vs_sma = (prices[-1] - sma20) / sma20

        if return_20d > REGIME_BULL_RETURN_THRESHOLD and price_vs_sma > 0:
            regime = MarketRegime.BULL
        elif return_20d < REGIME_BEAR_RETURN_THRESHOLD or (
            volatility_20d > REGIME_HIGH_VOL_THRESHOLD and price_vs_sma < 0
        ):
            regime = MarketRegime.BEAR
        else:
            regime = MarketRegime.LATERAL

        logger.info(
            "Regime: %s | return_20d=%.2f%% | vol=%.2f%% | vs_sma=%.2f%%",
            regime.value, return_20d * 100, volatility_20d * 100, price_vs_sma * 100,
        )

        return RegimeState(
            regime=regime.value,
            multiplier=multipliers.get(regime.value),
            return_20d=return_20d,
            volatility_20d=volatility_20d,
            price_vs_sma=price_vs_sma,
        )

    except Exception as e:
        logger.error("Regime detection failed: %s — defaulting to LATERAL", e)
        return _build_state(MarketRegime.LATERAL, multipliers, notes=str(e))


def _build_state(regime: MarketRegime, multipliers: RegimeMultipliers, notes: str = "") -> RegimeState:
    return RegimeState(
        regime=regime.value,
        multiplier=multipliers.get(regime.value),
        notes=notes,
    )
