from __future__ import annotations

import asyncio
import logging
import time
from datetime import datetime, UTC

from config.constants import (
    LIMIT_ORDER_TIMEOUT_MINUTES,
    LIMIT_ORDER_EXPIRY_SECONDS,
    EXECUTOR_FILL_POLL_INTERVAL,
    EXECUTOR_FILL_MAX_RETRIES,
    EXECUTOR_FOK_URGENCY_THRESHOLD,
    EXECUTOR_FOK_MIN_ASK_DEPTH_USDC,
    EXECUTOR_FOK_RESIDUAL_THRESHOLD,
)
from core.models.market import Market
from core.models.signal import Signal
from core.models.trade import Trade
from core.enums import ExecutionStatus, OrderType
from core.exceptions import ExecutionError
from infrastructure.market.polymarket import place_limit_order, cancel_order, get_open_orders, get_order_fill, get_clob_price, get_order_book, get_token_balance
from phase1.domain.router import classify_domain, DomainType
from phase2.ledger import build_trade_id, record_trade
from phase2.position import token_price as get_token_price
from phase2.sizing import SizingResult

logger = logging.getLogger(__name__)

# Mapeo DomainType (router interno) → string Le (2026) usado en position.py
_LE_DOMAIN_MAP: dict[DomainType, str] = {
    DomainType.POLITICS: "Politics",
    DomainType.SPORTS:   "Sports",
    DomainType.CRYPTO:   "Crypto",
    DomainType.MACRO:    "Finance",
    DomainType.GENERAL:  "default",
}


def _infer_le_domain(market: Market) -> str:
    """Mapea un Market al dominio Le (2026) reutilizando classify_domain.

    Args:
        market: Datos del mercado con tags y question.

    Returns:
        Dominio Le: "Politics" | "Sports" | "Crypto" | "Finance" | "default".
    """
    domain_type = classify_domain(market.tags, market.question)
    return _LE_DOMAIN_MAP.get(domain_type, "default")


async def _select_order_type(
    market_id: str,
    temporal_urgency: float,
    sizing_usdc: float,
) -> tuple[OrderType, int | None]:
    """Selecciona el tipo de orden óptimo según urgencia y liquidez disponible.

    Literatura: arXiv 2602.10798 — la agresividad óptima de la orden depende
    conjuntamente de urgencia temporal Y liquidez disponible, no de urgencia sola.
    FOK falla sistemáticamente en mercados thin aunque la urgencia sea alta.

    Args:
        market_id:        Token ID del mercado.
        temporal_urgency: Score de urgencia temporal [0, 1].
        sizing_usdc:      Monto a invertir en USDC.

    Returns:
        Tuple (OrderType, expiration) — expiration=None para FOK.
    """
    gtd_expiration = int(time.time()) + LIMIT_ORDER_EXPIRY_SECONDS

    if temporal_urgency < EXECUTOR_FOK_URGENCY_THRESHOLD:
        return OrderType.LIMIT_GTD, gtd_expiration

    # Urgencia alta: verificar profundidad ask antes de comprometer FOK
    try:
        book = await get_order_book(market_id)
        if book.ask_depth_usdc >= EXECUTOR_FOK_MIN_ASK_DEPTH_USDC:
            logger.info(
                "FOK selected | urgency=%.2f | ask_depth=%.2f >= threshold=%.2f",
                temporal_urgency, book.ask_depth_usdc, EXECUTOR_FOK_MIN_ASK_DEPTH_USDC,
            )
            return OrderType.MARKET_FOK, None
    except Exception as e:
        logger.warning("Could not verify ask depth for FOK selection — falling back to GTD: %s", e)

    logger.info(
        "GTD selected despite high urgency=%.2f — insufficient ask depth (< %.2f USDC)",
        temporal_urgency, EXECUTOR_FOK_MIN_ASK_DEPTH_USDC,
    )
    return OrderType.LIMIT_GTD, gtd_expiration


async def execute(
    signal: Signal,
    sizing: SizingResult,
    cycle_id: str,
    market: Market,
) -> Trade:
    """Ejecuta una orden en Polymarket según la señal y el sizing calculado.

    Estrategia:
    1. Orden LÍMITE pasiva al mid-price (minimiza fees maker vs taker)
    2. Si urgencia alta → orden de mercado directa

    Args:
        signal:   Señal de Fase 1 con acción y probabilidad.
        sizing:   Resultado del motor Kelly con monto y fees.
        cycle_id: ID del ciclo para trazabilidad.
        market:   Datos del mercado — necesario para domain y resolution_date.

    Returns:
        Trade con el registro de la ejecución.
    """
    # Para YES: compramos token YES → market_id = signal.market_id
    # Para NO:  compramos token NO  → market_id = signal.no_token_id
    market_id = signal.market_id if signal.action != "NO" else signal.no_token_id
    side = "BUY"  # siempre BUY — compramos el token del outcome apostado
    trade_id = build_trade_id(
        market_id=market_id,
        action=signal.action,
        estimated_probability=signal.estimated_probability,
        sizing_usdc=sizing.sizing_usdc,
    )

    # Polymarket exige precio con máximo 2 decimales (maker amount)
    # y taker amount (size × price) con máximo 4-5 decimales según el mercado.
    # Redondeamos precio a 2 decimales para garantizar ambas restricciones.
    token_price = round(get_token_price(signal), 2)

    order_type, expiration = await _select_order_type(
        market_id=market_id,
        temporal_urgency=signal.temporal_urgency,
        sizing_usdc=sizing.sizing_usdc,
    )
    price = token_price

    try:
        # Obtener precio real del libro — Polymarket hace price improvement:
        # si colocas BUY a 0.72 pero best_ask=0.45, el fill ocurre a 0.45.
        # size = sizing_usdc / token_price daría contratos incorrectos (gastarías menos USDC).
        # Usamos best_ask como precio de ejecución real para calcular size correcto.
        # Docs: docs.polymarket.com/concepts/order-lifecycle — "price improvement always benefits the taker"
        book = await get_clob_price(market_id)
        if book.best_ask <= 0:
            raise ExecutionError(
                f"No ask-side liquidity — best ask: {book.best_ask:.4f}"
            )
        if book.best_ask > price + 0.05:
            raise ExecutionError(
                f"Best ask {book.best_ask:.4f} > model price {price:.4f} + tolerance — insufficient liquidity at target"
            )

        # Usar best_ask como precio real de ejecución
        # tick size: int(x * 100) / 100 para 2 decimales exactos (evita float dirty)
        exec_price = int(book.best_ask * 100) / 100

        # size = contratos a comprar (2 decimales máx — requerido por Polymarket)
        # ROUNDING_CONFIG parcheado en polymarket.py resuelve el bug #253 de py-clob-client
        size = round(sizing.sizing_usdc / exec_price, 2)
        price = exec_price

        result = await place_limit_order(
            market_id=market_id,
            side=side,
            price=price,
            size=size,
            order_type="GTD" if expiration else "FOK",
            expiration=expiration,
        )

        # Verificar fill real en Polymarket — una orden aceptada puede expirar sin llenarse
        fill = await _poll_fill(market_id, retries=EXECUTOR_FILL_MAX_RETRIES, interval=EXECUTOR_FILL_POLL_INTERVAL)
        if fill is None:
            raise ExecutionError("Order placed but no fill confirmed after retries — GTD may have expired")

        filled_price = float(fill.get("price", price))
        filled_size = float(fill.get("size", sizing.sizing_usdc / price))  # fill.size = contratos
        logger.info(
            "Fill confirmed | trade_id=%s | price=%.4f | size=%.2f",
            trade_id, filled_price, filled_size,
        )

        trade = Trade(
            trade_id=trade_id,
            cycle_id=cycle_id,
            market_id=market_id,
            condition_id=signal.market_id,  # siempre token_id_YES — identifica el mercado como evento
            action=signal.action,
            order_type=order_type.value,
            entry_price=filled_price,
            sizing_usdc=filled_price * filled_size,  # contratos × precio = USDC real gastado
            kelly_f=sizing.kelly_f_adjusted,
            fees_paid=sizing.estimated_fees,
            status=ExecutionStatus.EXECUTED.value,
            estimated_probability=signal.estimated_probability,
            domain=_infer_le_domain(market),
            resolution_date=market.resolution_date,
            market_question=market.question,
            timestamp_entry=datetime.now(UTC),
        )

        record_trade(trade)
        logger.info(
            "Order executed | trade_id=%s | market=%s | action=%s | price=%.4f | size=%.2f",
            trade_id, market_id, signal.action, filled_price, filled_size,
        )
        return trade

    except Exception as e:
        trade = Trade(
            trade_id=trade_id,
            cycle_id=cycle_id,
            market_id=market_id,
            condition_id=signal.market_id,
            action=signal.action,
            order_type=order_type.value,
            entry_price=price,
            sizing_usdc=sizing.sizing_usdc,
            kelly_f=sizing.kelly_f_adjusted,
            fees_paid=0.0,
            status=ExecutionStatus.ABORTED.value,
            abort_reason=str(e),
            estimated_probability=signal.estimated_probability,
            domain=_infer_le_domain(market),
            resolution_date=market.resolution_date,
            market_question=market.question,
            timestamp_entry=datetime.now(UTC),
        )
        record_trade(trade)
        logger.error("Order execution failed | trade_id=%s | reason=%s", trade_id, e)
        raise ExecutionError(str(e)) from e


async def sell_position(trade: Trade) -> dict:
    """Vende (cierra) una posición abierta en Polymarket.

    Envía una orden SELL del token comprado al precio de mercado (FOK).
    Se usa para take profit, stop loss, o salida manual.

    Args:
        trade: Trade abierto con market_id, action, sizing_usdc y entry_price.

    Returns:
        Respuesta de la API (dict con order_id, status).

    Raises:
        ExecutionError: si la orden de venta falla.
    """
    # El token a vender es el mismo que compramos
    market_id = trade.market_id  # ya contiene el token_id correcto (YES o NO)

    try:
        # Contratos reales on-chain — fuente de verdad para el balance disponible.
        # floor a 2 decimales para nunca exceder el balance (round puede superar por 0.01).
        import math
        raw_contracts = await get_token_balance(market_id)
        contracts = math.floor(raw_contracts * 100) / 100
        if contracts <= 0:
            raise ExecutionError(f"Token balance={raw_contracts:.4f} for trade {trade.trade_id[:16]} — nothing to sell")

        # Precio actual del mercado como límite — no entry_price (puede estar muy lejos del bid actual)
        # floor a 3 decimales para cumplir tick mínimo sin exceder el bid
        book = await get_clob_price(market_id)
        sell_price = math.floor(book.best_bid * 1000) / 1000 if book.best_bid > 0 else math.floor(book.mid_price * 1000) / 1000

        result = await place_limit_order(
            market_id=market_id,
            side="SELL",
            price=sell_price,
            size=contracts,
            order_type="FOK",
            expiration=None,
        )
        logger.info(
            "Position sold (FOK) | trade_id=%s | market=%s | contracts=%.4f",
            trade.trade_id, market_id, contracts,
        )

        # Fix: esperar lag de API (~2-5s) antes de consultar balance post-FOK.
        # Sin este sleep, get_token_balance() devuelve el balance pre-venta y
        # genera un falso positivo de "residual" aunque el FOK vendió todo.
        await asyncio.sleep(3)

        # Verificar residual real post-lag. Si quedan contratos > threshold, reintentar con GTD.
        residual = await get_token_balance(market_id)
        if residual > EXECUTOR_FOK_RESIDUAL_THRESHOLD:
            logger.warning(
                "FOK partial fill | trade_id=%s | residual=%.4f contracts — retrying with GTD",
                trade.trade_id, residual,
            )
            book = await get_clob_price(market_id)
            gtd_price = int(book.best_bid * 1000) / 1000 if book.best_bid > 0 else int(book.mid_price * 1000) / 1000
            gtd_expiration = int(time.time()) + LIMIT_ORDER_EXPIRY_SECONDS
            try:
                result = await place_limit_order(
                    market_id=market_id,
                    side="SELL",
                    price=gtd_price,
                    size=round(residual, 2),
                    order_type="GTD",
                    expiration=gtd_expiration,
                )
                logger.info(
                    "Residual sold (GTD) | trade_id=%s | contracts=%.4f | price=%.4f",
                    trade.trade_id, residual, gtd_price,
                )
            except Exception as gtd_exc:
                # "not enough balance" significa que el FOK ya vendió todo —
                # el balance post-sleep todavía era stale. El FOK fue exitoso.
                if "not enough balance" in str(gtd_exc).lower() or "balance: 0" in str(gtd_exc).lower():
                    logger.info(
                        "GTD retry — 'not enough balance' confirms FOK sold all | trade_id=%s",
                        trade.trade_id,
                    )
                    # result del FOK sigue siendo válido — lo retornamos sin error
                else:
                    raise

        return result
    except Exception as e:
        logger.error("sell_position failed | trade_id=%s | reason=%s", trade.trade_id, e)
        raise ExecutionError(str(e)) from e


async def _poll_fill(asset_id: str, retries: int, interval: int) -> dict | None:
    """Consulta Polymarket hasta confirmar fill o agotar reintentos.

    Args:
        asset_id: token_id del contrato comprado.
        retries:  número máximo de intentos.
        interval: segundos entre intentos.

    Returns:
        dict del fill si CONFIRMED, None si agota reintentos sin fill.
    """
    for attempt in range(1, retries + 1):
        await asyncio.sleep(interval)
        fill = await get_order_fill(asset_id)
        if fill:
            return fill
        logger.debug("Fill poll %d/%d — no fill yet for asset=%s", attempt, retries, asset_id[:16])
    return None


async def abort(cycle_id: str, market_id: str, signal: Signal, sizing: SizingResult, reason: str, market: Market | None = None) -> Trade:
    """Registra un trade abortado en el Ledger sin enviar orden al mercado."""
    trade_id = build_trade_id(
        market_id=market_id,
        action=signal.action,
        estimated_probability=signal.estimated_probability,
        sizing_usdc=sizing.sizing_usdc,
    )

    trade = Trade(
        trade_id=trade_id,
        cycle_id=cycle_id,
        market_id=market_id,
        action=signal.action,
        order_type=OrderType.LIMIT_GTC.value,
        entry_price=signal.market_probability,
        sizing_usdc=sizing.sizing_usdc,
        kelly_f=sizing.kelly_f_adjusted,
        fees_paid=0.0,
        status=ExecutionStatus.ABORTED.value,
        abort_reason=reason,
        domain=_infer_le_domain(market) if market else "default",
        resolution_date=market.resolution_date if market else None,
        timestamp_entry=datetime.now(UTC),
    )
    record_trade(trade)
    logger.info("Trade aborted | trade_id=%s | reason=%s", trade_id, reason)
    return trade
