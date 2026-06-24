from __future__ import annotations

import logging

from aiogram import Router
from aiogram.filters import Command
from aiogram.types import Message

from infrastructure.db.sqlite import set_config, get_config

logger = logging.getLogger(__name__)
router = Router()

# Parámetros permitidos para modificar en caliente
_ALLOWED_PARAMS = {"kelly", "max_exposure", "regime", "debate_rounds"}


@router.message(Command("config"))
async def cmd_config(message: Message) -> None:
    """/config [param] [valor] — ajusta parámetros en caliente.

    Ejemplos:
        /config kelly 0.5
        /config max_exposure 500
        /config regime bear
        /config debate_rounds 3
    """
    parts = message.text.split()

    if len(parts) == 1:
        # Listar configuración actual
        lines = ["*Configuración actual:*"]
        for param in _ALLOWED_PARAMS:
            val = get_config(param, default="(default)")
            lines.append(f"• `{param}`: {val}")
        await message.answer("\n".join(lines), parse_mode="Markdown")
        return

    if len(parts) != 3:
        await message.answer("Uso: `/config [param] [valor]`\nParámetros: " + ", ".join(_ALLOWED_PARAMS), parse_mode="Markdown")
        return

    _, param, value = parts
    if param not in _ALLOWED_PARAMS:
        await message.answer(f"Parámetro desconocido: `{param}`\nDisponibles: {', '.join(_ALLOWED_PARAMS)}", parse_mode="Markdown")
        return

    set_config(param, value)
    logger.info("Config updated by user %s: %s=%s", message.from_user.id, param, value)
    await message.answer(f"✅ `{param}` → `{value}`", parse_mode="Markdown")
