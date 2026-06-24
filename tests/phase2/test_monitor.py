"""Tests para PositionMonitor — monitoreo de posiciones abiertas."""
import pytest
from datetime import datetime, UTC
from unittest.mock import AsyncMock, MagicMock, patch

from core.models.market import OrderBook
from core.models.trade import Trade
from core.enums import TradeResult as TradeResultEnum
from core.exceptions import CircuitBreakerError
from phase2.monitor import PositionMonitor


def _make_trade(
    entry_price: float = 0.50,
    sizing_usdc: float = 100.0,
    fees_paid: float = 2.0,
) -> Trade:
    return Trade(
        trade_id="test-trade-id",
        cycle_id="test-cycle-id",
        market_id="test-market",
        action="YES",
        order_type="LIMIT_GTC",
        entry_price=entry_price,
        sizing_usdc=sizing_usdc,
        kelly_f=0.10,
        fees_paid=fees_paid,
        status="EXECUTED",
    )


def _make_book(bid: float, ask: float) -> OrderBook:
    return OrderBook(
        market_id="test-market",
        best_bid=bid,
        best_ask=ask,
        bid_depth_usdc=0.0,
        ask_depth_usdc=0.0,
    )


# ---------------------------------------------------------------------------
# Detección de resolución por precio
# ---------------------------------------------------------------------------

class TestResolutionDetection:
    @pytest.mark.asyncio
    async def test_win_detected_at_price_98(self):
        trade = _make_trade(entry_price=0.50)
        monitor = PositionMonitor(trade=trade, portfolio_usdc=1_000.0)

        book = _make_book(bid=0.98, ask=0.99)
        with patch("phase2.monitor.get_clob_price", new_callable=AsyncMock) as mock_price:
            with patch("phase2.monitor.record_result") as mock_record:
                mock_price.return_value = book
                result = await monitor._check_position()

        assert result is not None
        assert result.result == TradeResultEnum.WIN.value
        assert result.resolution_price == 1.0

    @pytest.mark.asyncio
    async def test_loss_detected_at_price_02(self):
        trade = _make_trade(entry_price=0.50)
        monitor = PositionMonitor(trade=trade, portfolio_usdc=1_000.0)

        book = _make_book(bid=0.01, ask=0.02)
        with patch("phase2.monitor.get_clob_price", new_callable=AsyncMock) as mock_price:
            with patch("phase2.monitor.record_result") as mock_record:
                mock_price.return_value = book
                result = await monitor._check_position()

        assert result is not None
        assert result.result == TradeResultEnum.LOSS.value
        assert result.resolution_price == 0.0

    @pytest.mark.asyncio
    async def test_no_resolution_at_mid_price(self):
        trade = _make_trade(entry_price=0.50)
        monitor = PositionMonitor(trade=trade, portfolio_usdc=1_000.0)

        book = _make_book(bid=0.55, ask=0.57)
        with patch("phase2.monitor.get_clob_price", new_callable=AsyncMock) as mock_price:
            mock_price.return_value = book
            result = await monitor._check_position()

        assert result is None


# ---------------------------------------------------------------------------
# Cálculo de PnL
# ---------------------------------------------------------------------------

class TestPnLCalculation:
    def test_pnl_positive_when_price_rises(self):
        trade = _make_trade(entry_price=0.50, sizing_usdc=100.0, fees_paid=2.0)
        monitor = PositionMonitor(trade=trade, portfolio_usdc=1_000.0)
        pnl = monitor._compute_pnl(current_price=0.70)
        # contracts = 100/0.50 = 200, gain = (0.70-0.50)*200 - 2 = 38
        assert pnl == pytest.approx(38.0, abs=0.01)

    def test_pnl_negative_when_price_drops(self):
        trade = _make_trade(entry_price=0.50, sizing_usdc=100.0, fees_paid=2.0)
        monitor = PositionMonitor(trade=trade, portfolio_usdc=1_000.0)
        pnl = monitor._compute_pnl(current_price=0.30)
        # contracts = 200, loss = (0.30-0.50)*200 - 2 = -42
        assert pnl == pytest.approx(-42.0, abs=0.01)

    def test_pnl_zero_at_entry_minus_fees(self):
        trade = _make_trade(entry_price=0.50, sizing_usdc=100.0, fees_paid=2.0)
        monitor = PositionMonitor(trade=trade, portfolio_usdc=1_000.0)
        pnl = monitor._compute_pnl(current_price=0.50)
        assert pnl == pytest.approx(-2.0, abs=0.01)  # solo fees


# ---------------------------------------------------------------------------
# Circuit Breaker
# ---------------------------------------------------------------------------

class TestCircuitBreaker:
    def test_circuit_breaker_triggers_on_large_loss(self):
        trade = _make_trade(sizing_usdc=1_000.0)
        portfolio = 1_000.0
        monitor = PositionMonitor(trade=trade, portfolio_usdc=portfolio)

        # Pérdida del 10% del portfolio en un solo check → supera límite del 5%
        large_loss = -(portfolio * 0.10)
        with pytest.raises(CircuitBreakerError):
            monitor._check_circuit_breaker(large_loss)

    def test_circuit_breaker_does_not_trigger_on_small_loss(self):
        trade = _make_trade()
        monitor = PositionMonitor(trade=trade, portfolio_usdc=1_000.0)
        monitor._check_circuit_breaker(-10.0)  # pérdida pequeña — no debe lanzar

    def test_circuit_breaker_accumulates_losses(self):
        trade = _make_trade()
        portfolio = 1_000.0
        monitor = PositionMonitor(trade=trade, portfolio_usdc=portfolio)
        # Dos pérdidas pequeñas que juntas superan el 5%
        monitor._check_circuit_breaker(-25.0)  # 2.5%
        with pytest.raises(CircuitBreakerError):
            monitor._check_circuit_breaker(-30.0)  # acumulado 5.5% > 5%


# ---------------------------------------------------------------------------
# Manejo de errores de red
# ---------------------------------------------------------------------------

class TestNetworkErrors:
    @pytest.mark.asyncio
    async def test_returns_none_on_fetch_error(self):
        trade = _make_trade()
        monitor = PositionMonitor(trade=trade, portfolio_usdc=1_000.0)

        with patch("phase2.monitor.get_clob_price", new_callable=AsyncMock) as mock_price:
            mock_price.side_effect = Exception("Network error")
            result = await monitor._check_position()

        assert result is None  # no crash, sigue monitoreando


# ---------------------------------------------------------------------------
# Stop event
# ---------------------------------------------------------------------------

class TestStopEvent:
    @pytest.mark.asyncio
    async def test_stop_exits_run_loop(self):
        trade = _make_trade()
        monitor = PositionMonitor(trade=trade, portfolio_usdc=1_000.0, poll_interval_seconds=1)
        monitor.stop()

        result = await monitor.run()
        assert result is None
