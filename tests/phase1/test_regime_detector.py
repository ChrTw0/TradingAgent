"""Tests para el detector de régimen de mercado."""
import pytest
from unittest.mock import AsyncMock, patch

from core.models.regime import RegimeMultipliers
from core.enums import MarketRegime
from phase1.regime.detector import detect_regime


class TestRegimeDetection:
    @pytest.mark.asyncio
    async def test_bull_regime_detected(self):
        # Retorno positivo + precio sobre SMA → BULL
        prices = [100.0] * 10 + [110.0] * 11  # +10% retorno
        with patch("phase1.regime.detector.get_market_chart", new_callable=AsyncMock) as mock:
            mock.return_value = prices
            state = await detect_regime()
        assert state.regime == MarketRegime.BULL.value

    @pytest.mark.asyncio
    async def test_bear_regime_detected(self):
        # Retorno negativo pronunciado → BEAR
        prices = [100.0] * 10 + [88.0] * 11  # -12% retorno
        with patch("phase1.regime.detector.get_market_chart", new_callable=AsyncMock) as mock:
            mock.return_value = prices
            state = await detect_regime()
        assert state.regime == MarketRegime.BEAR.value

    @pytest.mark.asyncio
    async def test_lateral_regime_detected(self):
        # Retorno plano → LATERAL
        prices = [100.0] * 21
        with patch("phase1.regime.detector.get_market_chart", new_callable=AsyncMock) as mock:
            mock.return_value = prices
            state = await detect_regime()
        assert state.regime == MarketRegime.LATERAL.value

    @pytest.mark.asyncio
    async def test_defaults_to_lateral_on_error(self):
        with patch("phase1.regime.detector.get_market_chart", new_callable=AsyncMock) as mock:
            mock.side_effect = Exception("API error")
            state = await detect_regime()
        assert state.regime == MarketRegime.LATERAL.value

    @pytest.mark.asyncio
    async def test_defaults_to_lateral_on_insufficient_data(self):
        with patch("phase1.regime.detector.get_market_chart", new_callable=AsyncMock) as mock:
            mock.return_value = [100.0]  # solo 1 precio
            state = await detect_regime()
        assert state.regime == MarketRegime.LATERAL.value

    @pytest.mark.asyncio
    async def test_multiplier_matches_regime(self):
        prices = [100.0] * 10 + [110.0] * 11
        multipliers = RegimeMultipliers(bull=1.0, lateral=0.75, bear=0.40)
        with patch("phase1.regime.detector.get_market_chart", new_callable=AsyncMock) as mock:
            mock.return_value = prices
            state = await detect_regime(multipliers)
        assert state.multiplier == 1.0
