from __future__ import annotations

import asyncio
import json
import logging
from typing import Callable, Awaitable

import websockets

from config.settings import settings

logger = logging.getLogger(__name__)

WS_URL_MARKET = (settings.polymarket_ws_url or "wss://ws-subscriptions-clob.polymarket.com/ws") + "/market"
WS_URL_USER   = (settings.polymarket_ws_url or "wss://ws-subscriptions-clob.polymarket.com/ws") + "/user"

# Tipo de callback: recibe el mensaje parseado
MessageHandler = Callable[[dict], Awaitable[None]]


async def subscribe_market_channel(
    market_id: str,
    on_message: MessageHandler,
    stop_event: asyncio.Event | None = None,
) -> None:
    """Suscribe al Market Channel de Polymarket para un contrato.

    Recibe updates de orderbook en tiempo real sin autenticación.
    Usado por Shock Guard (Fase 2) y monitoreo de posición.

    Args:
        market_id:  Token ID del contrato.
        on_message: Coroutine llamada por cada mensaje recibido.
        stop_event: Si se setea, cierra la conexión limpiamente.
    """
    subscribe_msg = json.dumps({
        "assets_ids": [market_id],
        "type": "market",
        "custom_feature_enabled": True,
    })

    while True:
        try:
            async with websockets.connect(WS_URL_MARKET) as ws:
                await ws.send(subscribe_msg)
                logger.info("WebSocket subscribed: market=%s", market_id)

                while True:
                    if stop_event and stop_event.is_set():
                        logger.info("WebSocket stop requested for market=%s", market_id)
                        return

                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=30.0)
                        data = json.loads(raw)
                        await on_message(data)
                    except asyncio.TimeoutError:
                        # Heartbeat: enviar ping para mantener conexión
                        await ws.ping()

        except websockets.ConnectionClosed as e:
            logger.warning("WebSocket closed for %s: %s — reconnecting in 3s", market_id, e)
            await asyncio.sleep(3)
        except Exception as e:
            logger.error("WebSocket error for %s: %s — reconnecting in 5s", market_id, e)
            await asyncio.sleep(5)


async def subscribe_user_channel(
    on_message: MessageHandler,
    stop_event: asyncio.Event | None = None,
) -> None:
    """Suscribe al User Channel de Polymarket (requiere auth).

    Recibe notificaciones de órdenes propias (filled, cancelled).
    """
    subscribe_msg = json.dumps({
        "auth": {
            "apiKey": settings.polymarket_api_key,
            "secret": settings.polymarket_api_secret,
            "passphrase": settings.polymarket_api_passphrase,
        },
        "type": "User",
    })

    while True:
        try:
            async with websockets.connect(WS_URL_USER) as ws:
                await ws.send(subscribe_msg)
                logger.info("WebSocket User Channel connected")

                while True:
                    if stop_event and stop_event.is_set():
                        return
                    try:
                        raw = await asyncio.wait_for(ws.recv(), timeout=30.0)
                        data = json.loads(raw)
                        await on_message(data)
                    except asyncio.TimeoutError:
                        await ws.ping()

        except websockets.ConnectionClosed as e:
            logger.warning("User channel closed: %s — reconnecting in 3s", e)
            await asyncio.sleep(3)
        except Exception as e:
            logger.error("User channel error: %s — reconnecting in 5s", e)
            await asyncio.sleep(5)
