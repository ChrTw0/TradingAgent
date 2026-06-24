from __future__ import annotations

import logging

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

logger = logging.getLogger(__name__)
router = Router()

# Estado global del agente — gestionado por el orchestrator
_agent_state: dict = {"running": False, "paused": False, "sleeping": False, "auto_sell": False}


def get_agent_state() -> dict:
    return _agent_state


@router.message(Command("start"))
async def cmd_start(message: Message) -> None:
    _agent_state["running"] = True
    _agent_state["paused"] = False
    await message.answer("✅ TradingAgent iniciado.")
    logger.info("Agent started by user %s", message.from_user.id)


@router.message(Command("pause"))
async def cmd_pause(message: Message) -> None:
    _agent_state["paused"] = True
    await message.answer("⏸️ Agente pausado. Monitoreo activo.")
    logger.info("Agent paused by user %s", message.from_user.id)


@router.message(Command("resume"))
async def cmd_resume(message: Message) -> None:
    _agent_state["paused"] = False
    await message.answer("▶️ Agente reanudado.")
    logger.info("Agent resumed by user %s", message.from_user.id)


@router.message(Command("sleep"))
async def cmd_sleep(message: Message) -> None:
    """Modo nocturno: no abre posiciones nuevas, Shock Guard sigue activo."""
    args = message.text.split()
    duration = args[1] if len(args) > 1 else "8h"
    _agent_state["sleeping"] = True
    await message.answer(f"😴 Modo sleep activado ({duration}). Shock Guard activo.")
    logger.info("Agent sleep mode by user %s duration=%s", message.from_user.id, duration)


@router.message(Command("auto"))
async def cmd_auto(message: Message) -> None:
    """Modo auto: stop loss se ejecuta sin confirmación (para cuando duermes)."""
    _agent_state["auto_sell"] = True
    await message.answer("🤖 Modo AUTO activado. Stop loss se ejecutará sin confirmación.")
    logger.info("Auto sell mode activated by user %s", message.from_user.id)


@router.message(Command("manual"))
async def cmd_manual(message: Message) -> None:
    """Modo manual: stop loss pide confirmación antes de vender (default)."""
    _agent_state["auto_sell"] = False
    await message.answer("👤 Modo MANUAL activado. Stop loss pedirá confirmación.")
    logger.info("Manual sell mode activated by user %s", message.from_user.id)


@router.message(Command("kill"))
async def cmd_kill(message: Message) -> None:
    """Kill switch: cierra TODO inmediatamente."""
    _agent_state["running"] = False
    _agent_state["paused"] = True
    await message.answer("🔴 KILL SWITCH activado. Cerrando todas las posiciones.")
    logger.critical("Kill switch activated by user %s", message.from_user.id)
