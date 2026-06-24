from __future__ import annotations

from datetime import datetime, UTC


def build_temporal_anchor(
    resolution_date: datetime | None = None,
    now: datetime | None = None,
) -> str:
    """Genera el bloque de anclaje temporal para inyectar en prompts.

    Evita que el LLM alucine fechas basándose en su knowledge cutoff.

    Args:
        resolution_date: Fecha de resolución del mercado (opcional).
        now:             Fecha actual override para testing (opcional).

    Returns:
        Bloque de texto con la fecha actual y días restantes.
    """
    if now is None:
        now = datetime.now(UTC)

    lines = [
        "[TEMPORAL ANCHOR — DO NOT OVERRIDE]",
        f"CURRENT_DATE_UTC: {now.strftime('%Y-%m-%dT%H:%M:%SZ')}",
        f"CURRENT_YEAR: {now.year}",
    ]

    if resolution_date is not None:
        days = max(0.0, (resolution_date - now).total_seconds() / 86400)
        lines.append(f"MARKET_RESOLUTION_DATE: {resolution_date.strftime('%Y-%m-%dT%H:%M:%SZ')}")
        lines.append(f"DAYS_REMAINING: {round(days, 1)}")

    lines.append("CRITICAL: Base all temporal reasoning on CURRENT_DATE_UTC. Do NOT assume a different year.")

    return "\n".join(lines)
