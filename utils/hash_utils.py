from __future__ import annotations

import hashlib
import json
from datetime import datetime


def compute_trade_hash(
    market_id: str,
    action: str,
    estimated_probability: float,
    sizing_usdc: float,
    timestamp: datetime,
) -> str:
    """Genera un SHA-256 determinista para identificar un trade de forma única.

    Los mismos inputs siempre producen el mismo hash — sirve como
    ID inmutable en el Trade Ledger (SQLite).
    """
    payload = {
        "market_id": market_id,
        "action": action,
        "estimated_probability": round(estimated_probability, 6),
        "sizing_usdc": round(sizing_usdc, 4),
        "timestamp": timestamp.isoformat(),
    }
    serialized = json.dumps(payload, sort_keys=True)
    return hashlib.sha256(serialized.encode("utf-8")).hexdigest()


def compute_string_hash(text: str) -> str:
    """SHA-256 de un string arbitrario. Útil para deduplicar noticias."""
    return hashlib.sha256(text.encode("utf-8")).hexdigest()
