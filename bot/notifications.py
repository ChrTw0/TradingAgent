from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Router
from aiogram.exceptions import TelegramAPIError
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, CallbackQuery

from config.settings import settings
from config.constants import BOT_MAX_MESSAGE_LENGTH, BOT_PARSE_MODE
from core.models.trade import Trade, TradeResult
from core.models.signal import Signal
from core.models.regime import RegimeState

logger = logging.getLogger(__name__)


def _get_bot() -> Bot:
    if not settings.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN not configured. Add it to your .env file.")
    return Bot(token=settings.telegram_bot_token)


def _get_chat_id() -> str:
    if not settings.telegram_chat_id:
        raise RuntimeError("TELEGRAM_CHAT_ID not configured. Add it to your .env file.")
    return settings.telegram_chat_id


async def _send(text: str) -> None:
    """Envía un mensaje al chat configurado, truncando si excede el límite.

    # TODO: configurar TELEGRAM_BOT_TOKEN y TELEGRAM_CHAT_ID en .env para activar.
    # Por ahora falla silenciosamente si no están configurados.
    """
    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        logger.debug("Telegram no configurado — notificación omitida: %s", text[:80])
        return
    if len(text) > BOT_MAX_MESSAGE_LENGTH:
        text = text[:BOT_MAX_MESSAGE_LENGTH - 3] + "..."
    try:
        bot = _get_bot()
        await bot.send_message(
            chat_id=_get_chat_id(),
            text=text,
            parse_mode=BOT_PARSE_MODE,
        )
        await bot.session.close()
    except TelegramAPIError as e:
        logger.error("Telegram send failed: %s", e)


async def notify_trade_executed(trade: Trade, signal: Signal) -> None:
    await _send(
        f"✅ *Trade ejecutado*\n"
        f"Mercado: `{trade.market_id}`\n"
        f"Acción: *{trade.action}*\n"
        f"Precio entrada: `{trade.entry_price:.4f}`\n"
        f"Sizing: `{trade.sizing_usdc:.2f} USDC`\n"
        f"Kelly f: `{trade.kelly_f:.3f}`\n"
        f"Fees: `{trade.fees_paid:.2f} USDC`\n"
        f"Confianza: `{signal.confidence:.2f}`\n"
        f"Edge: `{signal.edge:.3f}`"
    )


async def notify_trade_aborted(signal: Signal, reason: str) -> None:
    await _send(
        f"❌ *Trade abortado*\n"
        f"Mercado: `{signal.market_id}`\n"
        f"Motivo: {reason}"
    )


async def notify_shock_guard(market_id: str, reason: str) -> None:
    await _send(
        f"⚡ *Shock Guard activado*\n"
        f"Mercado: `{market_id}`\n"
        f"Evento: {reason}"
    )


async def notify_circuit_breaker(daily_loss: float, limit: float) -> None:
    await _send(
        f"🔴 *Circuit Breaker activado*\n"
        f"Pérdida diaria: `{daily_loss:.2f} USDC`\n"
        f"Límite: `{limit:.2f} USDC`\n"
        f"_Todas las posiciones en evaluación_"
    )


async def notify_regime_change(old: str, new: RegimeState) -> None:
    await _send(
        f"🌡️ *Cambio de régimen*\n"
        f"{old} → *{new.regime}*\n"
        f"Multiplicador Kelly: `{new.multiplier}`\n"
        f"Retorno 20d: `{(new.return_20d or 0) * 100:.1f}%`"
    )


async def notify_reflection(report: str) -> None:
    await _send(
        f"🧠 *Reflexión — El Filósofo*\n\n{report}"
    )


async def notify_take_profit(market_id: str, pnl: float) -> None:
    await _send(
        f"✅ *Take Profit ejecutado*\n"
        f"Mercado: `{market_id}`\n"
        f"PnL realizado: `{pnl:+.2f} USDC`"
    )


async def notify_stop_loss(market_id: str, pnl: float) -> None:
    await _send(
        f"🛑 *Stop Loss ejecutado*\n"
        f"Mercado: `{market_id}`\n"
        f"Pérdida realizada: `{pnl:+.2f} USDC`\n"
        f"_Posición cerrada automáticamente_"
    )


# ---------------------------------------------------------------------------
# Confirmación de stop loss manual
# ---------------------------------------------------------------------------
_CB_SL_CONFIRM = "stoploss:confirm"
_CB_SL_REJECT  = "stoploss:reject"
SL_CONFIRMED = "confirmed"
SL_REJECTED  = "rejected"
SL_TIMED_OUT = "timed_out"

router = Router()
_pending_sl: dict[int, asyncio.Queue] = {}


async def request_stop_loss_confirm(market_id: str, pnl: float, timeout_seconds: int = 300) -> str:
    """Envía mensaje con botones ✅/❌ para confirmar stop loss manual.

    Returns SL_CONFIRMED | SL_REJECTED | SL_TIMED_OUT.
    Si Telegram no está configurado → SL_CONFIRMED (vende igual para proteger capital).
    """
    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        logger.warning("Telegram no configurado — stop loss auto-confirmado para %s", market_id)
        return SL_CONFIRMED

    keyboard = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ Vender ahora", callback_data=_CB_SL_CONFIRM),
        InlineKeyboardButton(text="❌ Mantener", callback_data=_CB_SL_REJECT),
    ]])

    bot = _get_bot()
    msg = await bot.send_message(
        chat_id=_get_chat_id(),
        text=(
            f"🛑 *Stop Loss — Confirmación requerida*\n\n"
            f"Mercado: `{market_id[:20]}...`\n"
            f"Pérdida actual: `{pnl:+.2f} USDC`\n\n"
            f"_{'%.0f' % (timeout_seconds/60)} min para responder, luego vende automáticamente_"
        ),
        reply_markup=keyboard,
        parse_mode=BOT_PARSE_MODE,
    )
    await bot.session.close()

    result_queue: asyncio.Queue[str] = asyncio.Queue(maxsize=1)
    _pending_sl[msg.message_id] = result_queue

    try:
        return await asyncio.wait_for(result_queue.get(), timeout=timeout_seconds)
    except asyncio.TimeoutError:
        _pending_sl.pop(msg.message_id, None)
        logger.warning("Stop loss confirmation timed out for %s — auto-selling", market_id)
        return SL_CONFIRMED  # timeout → vende para proteger capital


@router.callback_query(lambda c: c.data in (_CB_SL_CONFIRM, _CB_SL_REJECT))
async def handle_stop_loss_callback(callback: CallbackQuery) -> None:
    message_id = callback.message.message_id
    queue = _pending_sl.pop(message_id, None)
    result = SL_CONFIRMED if callback.data == _CB_SL_CONFIRM else SL_REJECTED
    if queue:
        await queue.put(result)
    await callback.answer("Respuesta registrada.")
    await callback.message.edit_reply_markup(reply_markup=None)
    logger.info("Stop loss callback: %s for message=%s", result, message_id)


# ---------------------------------------------------------------------------
# Acción genérica sobre posición abierta (spike favorable / adverse drift)
# Reutilizable para cualquier alerta que requiera botones Vender / Conservar.
# ---------------------------------------------------------------------------
_CB_PA_SELL = "position_action:sell"
_CB_PA_HOLD = "position_action:hold"
PA_SELL     = "sell"
PA_HOLD     = "hold"
PA_TIMEOUT  = "timeout"

_pending_pa: dict[int, asyncio.Queue] = {}


async def request_position_action(
    title: str,
    market_id: str,
    body_lines: list[str],
    timeout_seconds: int = 300,
    default_on_timeout: str = PA_HOLD,
) -> str:
    """Envía alerta con botones ⚡ Vender / 📊 Conservar para una posición abierta.

    Reutilizable para spike favorable y adverse drift — solo cambia el texto y el default.

    Args:
        title:              Título del mensaje (primera línea en negrita).
        market_id:          ID del mercado (truncado a 20 chars en el mensaje).
        body_lines:         Líneas adicionales del cuerpo del mensaje.
        timeout_seconds:    Tiempo máximo de espera.
        default_on_timeout: PA_SELL o PA_HOLD — acción si el usuario no responde.

    Returns:
        PA_SELL | PA_HOLD | PA_TIMEOUT
    """
    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        logger.warning("Telegram no configurado — position_action default=%s para %s", default_on_timeout, market_id)
        return default_on_timeout

    keyboard = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="⚡ Vender ahora", callback_data=_CB_PA_SELL),
        InlineKeyboardButton(text="📊 Conservar",    callback_data=_CB_PA_HOLD),
    ]])

    body = "\n".join(body_lines)
    timeout_min = int(timeout_seconds / 60)
    default_label = "vende" if default_on_timeout == PA_SELL else "conserva"

    bot = _get_bot()
    msg = await bot.send_message(
        chat_id=_get_chat_id(),
        text=(
            f"*{title}*\n\n"
            f"Mercado: `{market_id[:20]}...`\n"
            f"{body}\n\n"
            f"_{timeout_min} min para responder, luego {default_label} automáticamente_"
        ),
        reply_markup=keyboard,
        parse_mode=BOT_PARSE_MODE,
    )
    await bot.session.close()

    result_queue: asyncio.Queue[str] = asyncio.Queue(maxsize=1)
    _pending_pa[msg.message_id] = result_queue

    try:
        return await asyncio.wait_for(result_queue.get(), timeout=timeout_seconds)
    except asyncio.TimeoutError:
        _pending_pa.pop(msg.message_id, None)
        logger.warning(
            "position_action timed out for %s — default=%s", market_id, default_on_timeout
        )
        return PA_TIMEOUT


@router.callback_query(lambda c: c.data in (_CB_PA_SELL, _CB_PA_HOLD))
async def handle_position_action_callback(callback: CallbackQuery) -> None:
    message_id = callback.message.message_id
    queue = _pending_pa.pop(message_id, None)
    result = PA_SELL if callback.data == _CB_PA_SELL else PA_HOLD
    if queue:
        await queue.put(result)
    await callback.answer("Respuesta registrada.")
    try:
        await callback.message.edit_reply_markup(reply_markup=None)
    except Exception:
        pass  # mensaje ya editado o expirado
    logger.info("position_action callback: %s for message=%s", result, message_id)


async def notify_reanalysis(market_id: str, price_move_pp: float) -> None:
    await _send(
        f"🔄 *Re-análisis disparado*\n"
        f"Mercado: `{market_id}`\n"
        f"Movimiento de precio: `{price_move_pp:+.1f}pp`\n"
        f"_Re-corriendo Fase 1..._"
    )


async def notify_reanalysis_result(
    market_id: str,
    old_prob: float,
    new_prob: float,
    delta_pp: float,
    new_action: str,
    trigger_reason: str,
) -> None:
    """Notifica el resultado de un re-análisis periódico de posición abierta."""
    direction = "▲" if new_prob > old_prob else "▼"
    await _send(
        f"🔬 *Re-análisis completado*\n"
        f"Mercado: `{market_id[:32]}`\n"
        f"Probabilidad: `{old_prob:.0%}` → `{new_prob:.0%}` ({direction}`{delta_pp * 100:.1f}pp`)\n"
        f"Nueva acción estimada: *{new_action}*\n"
        f"Trigger: _{trigger_reason}_"
    )


async def notify_concept_drift(brier_trend: str) -> None:
    await _send(
        f"⚠️ *Concept drift detectado*\n"
        f"Brier Score: {brier_trend}\n"
        f"_Revisar heurísticas manualmente_"
    )


async def notify_daily_report(pnl: float, positions: int, brier: float, regime: str) -> None:
    await _send(
        f"📊 *Reporte diario*\n"
        f"PnL día: `{pnl:+.2f} USDC`\n"
        f"Posiciones abiertas: `{positions}`\n"
        f"Brier Score rolling: `{brier:.4f}`\n"
        f"Régimen: *{regime}*"
    )
