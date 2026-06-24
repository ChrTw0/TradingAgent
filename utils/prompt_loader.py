from __future__ import annotations

from datetime import datetime
from pathlib import Path
from string import Template

from utils.temporal_context import build_temporal_anchor

_PROMPTS_ROOT = Path(__file__).parent.parent / "prompts"


def load_prompt(
    phase: str,
    agent: str,
    variables: dict[str, str] | None = None,
    resolution_date: datetime | None = None,
) -> str:
    """Carga un prompt .md, inyecta variables y anclaje temporal.

    El bloque temporal se antepone automáticamente para evitar
    alucinaciones de fecha por parte del LLM.

    Args:
        phase:           Subcarpeta dentro de prompts/ (ej: "phase1", "phase3").
        agent:           Nombre del archivo sin extensión (ej: "trader").
        variables:       Diccionario de sustituciones $KEY → valor.
        resolution_date: Fecha de resolución del mercado (para DAYS_REMAINING).

    Returns:
        Contenido del prompt con variables sustituidas y anclaje temporal.

    Raises:
        FileNotFoundError: Si el archivo .md no existe.
    """
    path = _PROMPTS_ROOT / phase / f"{agent}.md"
    if not path.exists():
        raise FileNotFoundError(f"Prompt not found: {path}")

    text = path.read_text(encoding="utf-8")

    if variables:
        text = Template(text).safe_substitute(variables)

    temporal = build_temporal_anchor(resolution_date=resolution_date)

    return f"{temporal}\n\n{text}"
