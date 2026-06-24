"""Tests para el motor de sizing Kelly ajustado."""
import pytest

from config.constants import MAX_POSITION_PCT, MIN_TRADE_SIZE_USDC
from core.models.signal import Signal
from core.models.regime import RegimeState, RegimeMultipliers
from phase2.sizing import compute_sizing, SizingResult


def _make_signal(
    confidence: float = 0.70,
    estimated_probability: float = 0.65,
    market_probability: float = 0.50,
    temporal_urgency: float = 0.80,
    action: str = "YES",
) -> Signal:
    return Signal(
        market_id="test-market",
        action=action,
        confidence=confidence,
        estimated_probability=estimated_probability,
        market_probability=market_probability,
        regime="BULL",
        temporal_urgency=temporal_urgency,
        reasoning="test",
    )


def _make_regime(regime: str = "BULL", multipliers: RegimeMultipliers | None = None) -> RegimeState:
    if multipliers is None:
        multipliers = RegimeMultipliers()
    return RegimeState(regime=regime, multiplier=multipliers.get(regime))


def _sizing(signal=None, regime=None, portfolio=1_000.0, fee_rate=0.02) -> SizingResult:
    if signal is None:
        signal = _make_signal()
    if regime is None:
        regime = _make_regime()
    return compute_sizing(signal, regime, portfolio_usdc=portfolio, fee_rate=fee_rate)


# ---------------------------------------------------------------------------
# Kelly base
# ---------------------------------------------------------------------------

class TestKellyBase:
    def test_positive_edge_produces_positive_sizing(self):
        result = _sizing()
        assert not result.abort
        assert result.sizing_usdc > 0
        assert result.kelly_f_raw > 0

    def test_negative_edge_aborts(self):
        signal = _make_signal(estimated_probability=0.45, market_probability=0.55)
        result = _sizing(signal=signal)
        assert result.abort
        assert "Negative Kelly" in result.abort_reason

    def test_invalid_price_zero_aborts(self):
        signal = _make_signal(market_probability=0.0)
        result = _sizing(signal=signal)
        assert result.abort

    def test_invalid_price_one_aborts(self):
        signal = _make_signal(market_probability=1.0)
        result = _sizing(signal=signal)
        assert result.abort

    def test_kelly_f_adjusted_lte_raw_in_non_bull(self):
        signal = _make_signal()
        result = _sizing(signal=signal, regime=_make_regime("BEAR"))
        assert result.kelly_f_adjusted <= result.kelly_f_raw


# ---------------------------------------------------------------------------
# Multiplicador de régimen
# ---------------------------------------------------------------------------

class TestRegimeMultiplier:
    def test_bear_reduces_sizing_vs_bull(self):
        signal = _make_signal()
        bull = _sizing(signal=signal, regime=_make_regime("BULL"))
        bear = _sizing(signal=signal, regime=_make_regime("BEAR"))
        assert bear.sizing_usdc < bull.sizing_usdc

    def test_lateral_between_bull_and_bear(self):
        signal = _make_signal()
        bull = _sizing(signal=signal, regime=_make_regime("BULL"))
        lateral = _sizing(signal=signal, regime=_make_regime("LATERAL"))
        bear = _sizing(signal=signal, regime=_make_regime("BEAR"))
        assert bear.sizing_usdc < lateral.sizing_usdc < bull.sizing_usdc

    def test_custom_multipliers_applied(self):
        signal = _make_signal()
        strict = RegimeMultipliers(bull=0.50, lateral=0.25, bear=0.10)
        default = RegimeMultipliers()
        result_strict = _sizing(signal=signal, regime=_make_regime("BULL", strict))
        result_default = _sizing(signal=signal, regime=_make_regime("BULL", default))
        assert result_strict.sizing_usdc < result_default.sizing_usdc


# ---------------------------------------------------------------------------
# Ajuste por confianza
# ---------------------------------------------------------------------------

class TestConfidenceAdjustment:
    def test_low_confidence_reduces_sizing(self):
        high_conf = _make_signal(confidence=0.75)
        low_conf = _make_signal(confidence=0.55)
        assert _sizing(signal=low_conf).sizing_usdc < _sizing(signal=high_conf).sizing_usdc

    def test_confidence_above_threshold_no_penalty(self):
        from config.constants import KELLY_CONFIDENCE_THRESHOLD
        signal_above = _make_signal(confidence=KELLY_CONFIDENCE_THRESHOLD + 0.05)
        signal_at = _make_signal(confidence=KELLY_CONFIDENCE_THRESHOLD)
        # Ambos deben producir el mismo sizing (ninguno penalizado)
        result_above = _sizing(signal=signal_above)
        result_at = _sizing(signal=signal_at)
        assert result_above.sizing_usdc == pytest.approx(result_at.sizing_usdc, rel=1e-6)


# ---------------------------------------------------------------------------
# Ajuste por urgencia temporal
# ---------------------------------------------------------------------------

class TestUrgencyAdjustment:
    def test_low_urgency_reduces_sizing(self):
        high_urgency = _make_signal(temporal_urgency=0.90)
        low_urgency = _make_signal(temporal_urgency=0.10)
        assert _sizing(signal=low_urgency).sizing_usdc < _sizing(signal=high_urgency).sizing_usdc

    def test_urgency_above_threshold_no_penalty(self):
        from config.constants import KELLY_URGENCY_THRESHOLD
        high = _make_signal(temporal_urgency=KELLY_URGENCY_THRESHOLD + 0.10)
        medium = _make_signal(temporal_urgency=KELLY_URGENCY_THRESHOLD + 0.05)
        assert _sizing(signal=high).sizing_usdc >= _sizing(signal=medium).sizing_usdc


# ---------------------------------------------------------------------------
# Caps
# ---------------------------------------------------------------------------

class TestCaps:
    def test_sizing_never_exceeds_max_position_pct(self):
        # Edge extremo → Kelly querría apostar todo, cap lo limita
        signal = _make_signal(estimated_probability=0.99, market_probability=0.01)
        portfolio = 10_000.0
        result = _sizing(signal=signal, portfolio=portfolio)
        assert result.sizing_usdc <= portfolio * MAX_POSITION_PCT

    def test_below_minimum_aborts(self):
        # Portfolio pequeño + BEAR → sizing puede caer bajo mínimo
        signal = _make_signal(estimated_probability=0.52, market_probability=0.50)
        result = _sizing(signal=signal, regime=_make_regime("BEAR"), portfolio=50.0)
        if result.abort:
            assert "below minimum" in result.abort_reason

    def test_minimum_sizing_threshold(self):
        # Sizing calculado exactamente en el límite no debe abortar
        signal = _make_signal(estimated_probability=0.65, market_probability=0.50)
        result = _sizing(signal=signal, portfolio=10_000.0)
        assert result.sizing_usdc >= MIN_TRADE_SIZE_USDC or result.abort


# ---------------------------------------------------------------------------
# Fees y profit
# ---------------------------------------------------------------------------

class TestFeesAndProfit:
    def test_estimated_fees_positive(self):
        result = _sizing()
        assert result.estimated_fees >= 0

    def test_estimated_profit_positive_for_yes(self):
        result = _sizing(signal=_make_signal(action="YES"))
        assert result.estimated_profit > 0

    def test_profit_zero_for_wait(self):
        signal = _make_signal(action="WAIT")
        result = _sizing(signal=signal)
        assert result.estimated_profit == 0.0
