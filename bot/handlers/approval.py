from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Router
from aiogram.types import InlineKeyboardButton, InlineKeyboardMarkup, CallbackQuery

from config.settings import settings
from config.constants import APPROVAL_TIMEOUT_MINUTES, BOT_PARSE_MODE
from core.models.signal import Signal

logger = logging.getLogger(__name__)
router = Router()

# Callbacks para los botones inline
_CB_APPROVE = "approval:approve"
_CB_REJECT = "approval:reject"
_CB_WAIT = "approval:wait"

# Resultados posibles
APPROVED = "approved"
REJECTED = "rejected"
TIMED_OUT = "timed_out"
WAIT_30 = "wait_30min"


def _get_bot() -> Bot:
    if not settings.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN not configured. Add it to your .env file.")
    return Bot(token=settings.telegram_bot_token)


def _get_chat_id() -> str:
    if not settings.telegram_chat_id:
        raise RuntimeError("TELEGRAM_CHAT_ID not configured. Add it to your .env file.")
    return settings.telegram_chat_id


async def request_approval(signal: Signal) -> str:
    """Envía señal de zona gris al usuario y espera aprobación.

    Zona gris: confianza entre GREY_ZONE_LOW y GREY_ZONE_HIGH.
    Sin respuesta en APPROVAL_TIMEOUT_MINUTES → TIMED_OUT (abort).

    # TODO: configurar TELEGRAM_BOT_TOKEN y TELEGRAM_CHAT_ID en .env para activar
    # aprobación interactiva. Por ahora, sin Telegram configurado la zona gris
    # hace auto-abort (TIMED_OUT) para no bloquear el pipeline.

    Returns:
        APPROVED | REJECTED | TIMED_OUT | WAIT_30
    """
    if not settings.telegram_bot_token or not settings.telegram_chat_id:
        logger.info(
            "Telegram no configurado — zona gris auto-abort para market=%s confidence=%.2f",
            signal.market_id, signal.confidence,
        )
        return TIMED_OUT

    bot = _get_bot()
    result_event: asyncio.Queue[str] = asyncio.Queue(maxsize=1)

    keyboard = InlineKeyboardMarkup(inline_keyboard=[[
        InlineKeyboardButton(text="✅ APROBAR", callback_data=_CB_APPROVE),
        InlineKeyboardButton(text="❌ RECHAZAR", callback_data=_CB_REJECT),
        InlineKeyboardButton(text="⏸️ ESPERAR 30min", callback_data=_CB_WAIT),
    ]])

    msg = await bot.send_message(
        chat_id=_get_chat_id(),
        text=(
            f"⚠️ *Zona gris — Aprobación requerida*\n\n"
            f"Mercado: `{signal.market_id}`\n"
            f"Acción: *{signal.action}*\n"
            f"Confianza: `{signal.confidence:.2f}`\n"
            f"Edge: `{signal.edge:.3f}`\n"
            f"Régimen: `{signal.regime}`\n\n"
            f"_{APPROVAL_TIMEOUT_MINUTES} min para responder, luego ABORT_"
        ),
        reply_markup=keyboard,
        parse_mode=BOT_PARSE_MODE,
    )
    await bot.session.close()

    # Registrar handler temporal para esta aprobación
    _pending_approvals[msg.message_id] = result_event

    try:
        result = await asyncio.wait_for(
            result_event.get(),
            timeout=APPROVAL_TIMEOUT_MINUTES * 60,
        )
        return result
    except asyncio.TimeoutError:
        logger.info("Approval timed out for market=%s", signal.market_id)
        _pending_approvals.pop(msg.message_id, None)
        return TIMED_OUT


# Registro de aprobaciones pendientes {message_id: Queue}
_pending_approvals: dict[int, asyncio.Queue] = {}


@router.callback_query(lambda c: c.data in (_CB_APPROVE, _CB_REJECT, _CB_WAIT))
async def handle_approval_callback(callback: CallbackQuery) -> None:
    """Procesa la respuesta del usuario a un botón inline."""
    message_id = callback.message.message_id
    queue = _pending_approvals.pop(message_id, None)

    result_map = {
        _CB_APPROVE: APPROVED,
        _CB_REJECT: REJECTED,
        _CB_WAIT: WAIT_30,
    }
    result = result_map[callback.data]

    if queue:
        await queue.put(result)

    await callback.answer(f"Respuesta: {result}")
    await callback.message.edit_reply_markup(reply_markup=None)
    logger.info("Approval callback received: %s for message=%s", result, message_id)
