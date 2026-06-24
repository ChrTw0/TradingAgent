"""Cola de candidatos persistida en SQLite.

Responsabilidad única: leer y escribir la tabla candidate_queue.
Sin lógica de scanning ni scoring.
"""
from __future__ import annotations

import json
import logging
import sqlite3
from datetime import datetime, UTC
from pathlib import Path

from config.settings import settings
from config.constants import SCANNER_TOP_N
from phase0.models import MarketCandidate, QueueStatus

logger = logging.getLogger(__name__)

_DEFAULT_DB = "data/tradingagent.db"
_TABLE = "candidate_queue"


def _db_path() -> Path:
    raw = settings.sqlite_path or _DEFAULT_DB
    path = Path(raw)
    path.parent.mkdir(parents=True, exist_ok=True)
    return path


def _connect() -> sqlite3.Connection:
    conn = sqlite3.connect(str(_db_path()))
    conn.row_factory = sqlite3.Row
    return conn


def init_queue() -> None:
    """Crea la tabla si no existe y migra columnas faltantes. Idempotente."""
    with _connect() as conn:
        conn.execute(f"""
            CREATE TABLE IF NOT EXISTS {_TABLE} (
                market_id       TEXT PRIMARY KEY,
                no_token_id     TEXT NOT NULL DEFAULT '',
                question        TEXT NOT NULL,
                yes_price       REAL NOT NULL,
                volume_24h      REAL NOT NULL,
                liquidity       REAL NOT NULL,
                spread          REAL NOT NULL,
                days_to_resolution REAL NOT NULL,
                score           REAL NOT NULL,
                mode            TEXT NOT NULL,
                tags            TEXT NOT NULL DEFAULT '[]',
                scanned_at      TEXT NOT NULL,
                status          TEXT NOT NULL DEFAULT 'pending',
                updated_at      TEXT
            )
        """)
        # Migraciones: añadir columnas faltantes si la tabla ya existía
        existing = {row[1] for row in conn.execute(f"PRAGMA table_info({_TABLE})")}
        if "tags" not in existing:
            conn.execute(f"ALTER TABLE {_TABLE} ADD COLUMN tags TEXT NOT NULL DEFAULT '[]'")
            logger.info("candidate_queue: migrated — added 'tags' column")
        if "no_token_id" not in existing:
            conn.execute(f"ALTER TABLE {_TABLE} ADD COLUMN no_token_id TEXT NOT NULL DEFAULT ''")
            logger.info("candidate_queue: migrated — added 'no_token_id' column")
        conn.commit()
    logger.debug("candidate_queue table ready")


def push_candidates(candidates: list[MarketCandidate]) -> int:
    """Inserta candidatos nuevos en la cola. No sobreescribe candidatos ya procesados
    en las últimas 4 horas — evita re-procesar los mismos mercados en loop.

    Retorna cantidad de candidatos realmente insertados como PENDING.
    """
    if not candidates:
        return 0
    with _connect() as conn:
        inserted = 0
        for c in candidates:
            # Solo insertar si el market_id no existe, o si existe pero fue
            # procesado (done/failed) hace más de 4 horas.
            row = conn.execute(
                f"SELECT status, updated_at FROM {_TABLE} WHERE market_id = ?",
                (c.market_id,),
            ).fetchone()

            if row is not None:
                status = row["status"]
                if status in (QueueStatus.PENDING.value, QueueStatus.PROCESSING.value):
                    # Ya está en cola activa — no tocar
                    continue
                # done/failed — solo re-insertar si pasaron más de 4 horas
                updated_at = row["updated_at"]
                if updated_at:
                    try:
                        last = datetime.fromisoformat(updated_at)
                        if (datetime.now(UTC) - last).total_seconds() < 4 * 3600:
                            continue  # procesado hace menos de 4h — skip
                    except ValueError:
                        pass

            conn.execute(f"""
                INSERT OR REPLACE INTO {_TABLE}
                    (market_id, no_token_id, question, yes_price, volume_24h, liquidity,
                     spread, days_to_resolution, score, mode, tags, scanned_at, status, updated_at)
                VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                c.market_id, c.no_token_id, c.question, c.yes_price, c.volume_24h,
                c.liquidity, c.spread, c.days_to_resolution, c.score,
                c.mode.value, json.dumps(c.tags),
                c.scanned_at.isoformat(),
                QueueStatus.PENDING.value,
                datetime.now(UTC).isoformat(),
            ))
            inserted += 1
        conn.commit()
    logger.info("Queue: pushed %d candidates (skipped already-processed)", inserted)
    return inserted


def pop_next() -> MarketCandidate | None:
    """Retorna el siguiente candidato PENDING con mayor score y lo marca PROCESSING."""
    with _connect() as conn:
        row = conn.execute(f"""
            SELECT * FROM {_TABLE}
            WHERE status = ?
            ORDER BY score DESC
            LIMIT 1
        """, (QueueStatus.PENDING.value,)).fetchone()

        if not row:
            return None

        conn.execute(f"""
            UPDATE {_TABLE} SET status = ?, updated_at = ? WHERE market_id = ?
        """, (QueueStatus.PROCESSING.value, datetime.now(UTC).isoformat(), row["market_id"]))
        conn.commit()

    return _row_to_candidate(row)


def mark_done(market_id: str) -> None:
    """Marca un candidato como procesado."""
    _update_status(market_id, QueueStatus.DONE)


def mark_failed(market_id: str) -> None:
    """Marca un candidato como fallido."""
    _update_status(market_id, QueueStatus.FAILED)


def pending_count() -> int:
    """Retorna cantidad de candidatos pendientes."""
    with _connect() as conn:
        row = conn.execute(
            f"SELECT COUNT(*) as n FROM {_TABLE} WHERE status = ?",
            (QueueStatus.PENDING.value,)
        ).fetchone()
        return row["n"] if row else 0


def reset_stale_processing(timeout_minutes: int = 10) -> int:
    """Devuelve a PENDING los candidatos atascados en PROCESSING más de N minutos.

    Protege contra crashes del pipeline que dejan candidatos en processing para siempre.
    Retorna cantidad de candidatos recuperados.
    """
    with _connect() as conn:
        result = conn.execute(f"""
            UPDATE {_TABLE}
            SET status = ?, updated_at = ?
            WHERE status = ?
              AND updated_at < datetime('now', '-{timeout_minutes} minutes')
        """, (QueueStatus.PENDING.value, datetime.now(UTC).isoformat(), QueueStatus.PROCESSING.value))
        conn.commit()
        recovered = result.rowcount
    if recovered:
        logger.info("Queue: recovered %d stale PROCESSING candidates", recovered)
    return recovered


def _update_status(market_id: str, status: QueueStatus) -> None:
    with _connect() as conn:
        conn.execute(
            f"UPDATE {_TABLE} SET status = ?, updated_at = ? WHERE market_id = ?",
            (status.value, datetime.now(UTC).isoformat(), market_id)
        )
        conn.commit()


def _row_to_candidate(row: sqlite3.Row) -> MarketCandidate:
    from phase0.models import ScannerMode
    try:
        tags = json.loads(row["tags"]) if row["tags"] else []
    except (ValueError, TypeError):
        tags = []
    return MarketCandidate(
        market_id=row["market_id"],
        no_token_id=row["no_token_id"] or "",
        question=row["question"],
        yes_price=row["yes_price"],
        volume_24h=row["volume_24h"],
        liquidity=row["liquidity"],
        spread=row["spread"],
        days_to_resolution=row["days_to_resolution"],
        score=row["score"],
        mode=ScannerMode(row["mode"]),
        tags=tags,
        scanned_at=datetime.fromisoformat(row["scanned_at"]),
    )
