"""Tests para las 6 condiciones de pre-trade validation.

Nota: la validación de liquidez por depth (InsufficientLiquidityError) fue
eliminada — en CLOB sampling markets el depth es siempre 0. El spread es
ahora el proxy de liquidez (condición 1).
"""
import pytest
from datetime import datetime, UTC

from core.models.signal import Signal
from core.models.market import Market, OrderBook
from core.exceptions import (
    SpreadTooWideError,
    InsufficientEdgeError,
    FeesTooHighError,
    SizingBelowMinimumError,
    PreTradeValidationError,
)
from phase2.validator import validate


def _make_signal(
    edge: float = 0.10,
    confidence: float = 0.70,
    alerts: list[str] | None = None,
    action: str = "YES",
) -> Signal:
    market_prob = 0.50
    estimated = market_prob + edge if action == "YES" else market_prob - edge
    return Signal(
        market_id="test-market",
        action=action,
        confidence=confidence,
        estimated_probability=estimated,
        market_probability=market_prob,
        regime="BULL",
        temporal_urgency=0.80,
        reasoning="test",
        alerts=alerts or [],
    )


def _make_market(spread: float = 0.02) -> Market:
    return Market(
        market_id="test-market",
        question="Test market?",
        category="test",
        resolution_date=datetime(2026, 12, 31, tzinfo=UTC),
        current_price_yes=0.50,
        volume_24h_usdc=0.0,
        volume_7d_usdc=0.0,
        spread=spread,
    )


def _call_validate(
    signal=None,
    market=None,
    sizing: float = 100.0,
    fees: float = 2.0,
    profit: float = 20.0,
    portfolio: float = 10_000.0,
    exposure: float = 0.0,
):
    if signal is None:
        signal = _make_signal()
    if market is None:
        market = _make_market()
    validate(
        signal=signal,
        market=market,
        portfolio_usdc=portfolio,
        current_exposure_usdc=exposure,
        proposed_sizing_usdc=sizing,
        estimated_fees=fees,
        estimated_profit=profit,
    )


# ---------------------------------------------------------------------------
# Happy path
# ---------------------------------------------------------------------------

class TestValidationPasses:
    def test_all_conditions_pass(self):
        _call_validate()

    def test_no_side_action(self):
        _call_validate(signal=_make_signal(action="NO", edge=0.10))


# ---------------------------------------------------------------------------
# Condición 1: spread (proxy de liquidez en CLOB sampling)
# ---------------------------------------------------------------------------

class TestSpread:
    def test_spread_at_limit_passes(self):
        from config.constants import MAX_SPREAD_PCT
        market = _make_market(spread=MAX_SPREAD_PCT)
        _call_validate(market=market)  # igual al límite → debe pasar

    def test_spread_above_limit_raises(self):
        market = _make_market(spread=0.20)
        with pytest.raises(SpreadTooWideError):
            _call_validate(market=market)

    def test_tight_spread_passes(self):
        market = _make_market(spread=0.01)
        _call_validate(market=market)


# ---------------------------------------------------------------------------
# Condición 2: edge mínimo
# ---------------------------------------------------------------------------

class TestEdge:
    def test_edge_below_minimum_raises(self):
        signal = _make_signal(edge=0.02)
        with pytest.raises(InsufficientEdgeError):
            _call_validate(signal=signal)

    def test_edge_at_minimum_passes(self):
        from config.constants import MIN_EDGE
        signal = _make_signal(edge=MIN_EDGE)
        _call_validate(signal=signal)

    def test_high_edge_passes(self):
        signal = _make_signal(edge=0.20)
        _call_validate(signal=signal)


# ---------------------------------------------------------------------------
# Condición 3: sin alerta de manipulación
# ---------------------------------------------------------------------------

class TestManipulation:
    def test_manipulation_alert_raises(self):
        signal = _make_signal(alerts=["Manipulation detected: bursty automation pattern"])
        with pytest.raises(PreTradeValidationError):
            _call_validate(signal=signal)

    def test_non_manipulation_alert_passes(self):
        signal = _make_signal(alerts=["Low confidence warning"])
        _call_validate(signal=signal)

    def test_no_alerts_passes(self):
        signal = _make_signal(alerts=[])
        _call_validate(signal=signal)


# ---------------------------------------------------------------------------
# Condición 4: sizing mínimo rentable
# ---------------------------------------------------------------------------

class TestSizingMinimum:
    def test_below_minimum_raises(self):
        with pytest.raises(SizingBelowMinimumError):
            _call_validate(sizing=5.0)

    def test_at_minimum_passes(self):
        from config.constants import MIN_TRADE_SIZE_USDC
        _call_validate(sizing=float(MIN_TRADE_SIZE_USDC))


# ---------------------------------------------------------------------------
# Condición 5: límite de exposición por mercado
# ---------------------------------------------------------------------------

class TestPositionLimit:
    def test_exceeds_max_position_raises(self):
        # MAX_POSITION_PCT = 10% → 10% de 10k = 1000 USDC máximo
        with pytest.raises(PreTradeValidationError):
            _call_validate(sizing=2_000.0, portfolio=10_000.0)

    def test_at_max_position_passes(self):
        from config.constants import MAX_POSITION_PCT
        portfolio = 10_000.0
        max_sizing = portfolio * MAX_POSITION_PCT
        _call_validate(sizing=max_sizing, portfolio=portfolio)


# ---------------------------------------------------------------------------
# Condición 6: ratio fees / profit
# ---------------------------------------------------------------------------

class TestFeeRatio:
    def test_fees_too_high_raises(self):
        with pytest.raises(FeesTooHighError):
            _call_validate(fees=8.0, profit=10.0)  # 80% > MAX_FEE_RATIO (30%)

    def test_fees_at_limit_passes(self):
        from config.constants import MAX_FEE_RATIO
        _call_validate(fees=MAX_FEE_RATIO * 10.0, profit=10.0)  # exactamente en el límite

    def test_zero_profit_skips_fee_check(self):
        # profit=0 → división por cero evitada, no debe lanzar FeesTooHighError
        _call_validate(fees=999.0, profit=0.0)
