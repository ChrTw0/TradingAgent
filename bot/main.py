from __future__ import annotations

import asyncio
import logging

from aiogram import Bot, Dispatcher
from aiogram.fsm.storage.memory import MemoryStorage

from config.settings import settings
from bot.handlers import commands_router, status_router, config_router, approval_router, stop_loss_router

logger = logging.getLogger(__name__)


def _get_bot() -> Bot:
    if not settings.telegram_bot_token:
        raise RuntimeError("TELEGRAM_BOT_TOKEN not configured. Add it to your .env file.")
    return Bot(token=settings.telegram_bot_token)


def build_dispatcher() -> Dispatcher:
    """Construye el Dispatcher con todos los routers registrados."""
    dp = Dispatcher(storage=MemoryStorage())
    dp.include_router(commands_router)
    dp.include_router(status_router)
    dp.include_router(config_router)
    dp.include_router(approval_router)
    dp.include_router(stop_loss_router)
    return dp


async def start_bot() -> None:
    """Inicia el bot en modo polling. Llamado por el orchestrator."""
    bot = _get_bot()
    dp = build_dispatcher()
    logger.info("Telegram bot starting...")
    await dp.start_polling(bot, allowed_updates=["message", "callback_query"])


async def stop_bot(bot: Bot) -> None:
    await bot.session.close()
    logger.info("Telegram bot stopped.")
