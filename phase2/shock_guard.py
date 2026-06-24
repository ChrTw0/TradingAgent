from __future__ import annotations

import asyncio
import logging

from config.constants import (
    SHOCK_PRICE_DROP_PCT,
    SHOCK_SPREAD_PCT,
    SHOCK_WINDOW_SECONDS,
)
from core.models.trade import Trade
from core.exceptions import ShockGuardActivatedError
from infrastructure.market.polymarket import cancel_order, get_open_orders
from infrastructure.market.websocket import subscribe_market_channel

logger = logging.getLogger(__name__)


class ShockGuard:
    """Capa táctica reactiva independiente del ciclo LLM.

    Monitorea el WebSocket tick-by-tick y actúa en emergencias
    sin esperar confirmación del agente LLM.

    Triggers:
    - Caída de precio > SHOCK_PRICE_DROP_PCT en < SHOCK_WINDOW_SECONDS
    - Spread bid-ask > SHOCK_SPREAD_PCT (colapso de liquidez)
    - Evento de resolución inesperado

    Inspirado en WebCryptoAgent (arXiv:2601.04687).
    """

    def __init__(self, trade: Trade) -> None:
        self._trade = trade
        self._stop_event = asyncio.Event()
        self._last_price: float | None = None
        self._price_timestamp: float | None = None
        self._activated = False

    async def run(self) -> None:
        """Inicia el monitoreo WebSocket en background."""
        logger.info("ShockGuard started | market=%s", self._trade.market_id)
        await subscribe_market_channel(
            market_id=self._trade.market_id,
            on_message=self._handle_message,
            stop_event=self._stop_event,
        )

    def stop(self) -> None:
        """Detiene el ShockGuard limpiamente al cerrar la posición."""
        self._stop_event.set()
        logger.info("ShockGuard stopped | market=%s", self._trade.market_id)

    @property
    def activated(self) -> bool:
        return self._activated

    async def _handle_message(self, data: dict | list) -> None:
        """Procesa cada mensaje del WebSocket y decide si actuar.

        Polymarket envía los mensajes como lista de eventos — iteramos cada uno.
        """
        try:
            events = data if isinstance(data, list) else [data]
            for event in events:
                if not isinstance(event, dict):
                    continue
                event_type = event.get("event_type") or event.get("type", "")

                if event_type == "price_change":
                    await self._check_price_drop(event)

                elif event_type == "book":
                    await self._check_spread(event)

                elif event_type == "resolution":
                    await self._handle_resolution(event)

        except ShockGuardActivatedError:
            raise
        except Exception as e:
            logger.warning("ShockGuard message error: %s", e)

    async def _check_price_drop(self, data: dict) -> None:
        """Detecta caída brusca de precio en ventana de tiempo."""
        import time
        current_price = float(data.get("price", 0))
        if current_price <= 0:
            return
        now = time.monotonic()

        if self._last_price is not None and self._price_timestamp is not None:
            elapsed = now - self._price_timestamp
            if elapsed <= SHOCK_WINDOW_SECONDS:
                drop = (self._last_price - current_price) / self._last_price
                if drop > SHOCK_PRICE_DROP_PCT:
                    await self._emergency_exit(
                        f"Price drop {drop:.1%} in {elapsed:.0f}s (threshold: {SHOCK_PRICE_DROP_PCT:.0%})"
                    )

        self._last_price = current_price
        self._price_timestamp = now

    async def _check_spread(self, data: dict) -> None:
        """Detecta colapso de liquidez por spread excesivo.

        Ignora spreads >= 0.50 — indica book vacío en sampling markets (bid~0.01/ask~0.99),
        no un colapso real de liquidez. Un colapso real no sube de golpe a 98%.
        """
        bids = data.get("bids", [])
        asks = data.get("asks", [])
        if not bids or not asks:
            return

        best_bid = float(bids[0]["price"])
        best_ask = float(asks[0]["price"])
        spread = best_ask - best_bid

        if spread >= 0.50:
            return  # book vacío — no es colapso real

        if spread > SHOCK_SPREAD_PCT:
            await self._emergency_exit(
                f"Spread collapse: {spread:.1%} > threshold {SHOCK_SPREAD_PCT:.0%}"
            )

    async def _handle_resolution(self, data: dict) -> None:
        """Detecta resolución inesperada del contrato."""
        logger.warning("Unexpected resolution event for market=%s", self._trade.market_id)
        self.stop()

    async def _emergency_exit(self, reason: str) -> None:
        """Cancela órdenes abiertas en el mercado afectado."""
        if self._activated:
            return

        self._activated = True
        logger.critical("SHOCK GUARD ACTIVATED | market=%s | reason=%s", self._trade.market_id, reason)

        try:
            open_orders = await get_open_orders(self._trade.market_id)
            for order in open_orders:
                order_id = order.get("id")
                if order_id:
                    await cancel_order(order_id)
                    logger.info("ShockGuard cancelled order=%s", order_id)
        except Exception as e:
            logger.error("ShockGuard emergency exit failed: %s", e)
        finally:
            self.stop()
            raise ShockGuardActivatedError(reason)
