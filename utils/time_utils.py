from __future__ import annotations

from datetime import datetime, UTC

from config.constants import (
    URGENCY_HIGH_DAYS,
    URGENCY_LOW_DAYS,
    CAPITAL_LOCK_URGENCY_THRESHOLD,
    CAPITAL_LOCK_PENALTY_MULTIPLIER,
)


def days_to_resolution(resolution_date: datetime, now: datetime | None = None) -> float:
    """Días restantes hasta la resolución del contrato."""
    if now is None:
        now = datetime.now(UTC)
    delta = resolution_date - now
    return max(0.0, delta.total_seconds() / 86400)


def theta_decay_score(resolution_date: datetime, now: datetime | None = None) -> float:
    """Score de urgencia temporal [0, 1] basado en días a resolución.

    - Contratos <= URGENCY_HIGH_DAYS  → score ~1.0 (máxima urgencia)
    - Contratos >= URGENCY_LOW_DAYS   → score ~0.0 (capital inmovilizado)
    - Escala lineal entre ambos extremos.

    Inspirado en arXiv:2602.21091 (long-horizon cost of capital).
    """
    days = days_to_resolution(resolution_date, now)

    if days <= URGENCY_HIGH_DAYS:
        return 1.0
    if days >= URGENCY_LOW_DAYS:
        return 0.0

    return 1.0 - (days - URGENCY_HIGH_DAYS) / (URGENCY_LOW_DAYS - URGENCY_HIGH_DAYS)


def capital_lock_penalty(resolution_date: datetime, now: datetime | None = None) -> float:
    """Multiplicador de penalización por inmovilización de capital.

    Si urgencia < CAPITAL_LOCK_URGENCY_THRESHOLD → multiplica Kelly
    por CAPITAL_LOCK_PENALTY_MULTIPLIER. De lo contrario retorna 1.0.
    """
    urgency = theta_decay_score(resolution_date, now)
    if urgency < CAPITAL_LOCK_URGENCY_THRESHOLD:
        return CAPITAL_LOCK_PENALTY_MULTIPLIER
    return 1.0
