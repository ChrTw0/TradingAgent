from __future__ import annotations

import json
import logging
import sqlite3
from contextlib import contextmanager
from datetime import datetime, UTC
from pathlib import Path
from typing import Generator

from config.settings import settings

logger = logging.getLogger(__name__)

def _get_db_path() -> str:
    if not settings.sqlite_path:
        raise RuntimeError("SQLITE_PATH not configured. Add it to your .env file.")
    return settings.sqlite_path


def _get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(_get_db_path(), check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


@contextmanager
def get_db() -> Generator[sqlite3.Connection, None, None]:
    """Context manager que provee una conexión con commit/rollback automático."""
    conn = _get_connection()
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_db() -> None:
    """Crea todas las tablas si no existen."""
    with get_db() as conn:
        conn.executescript("""
            CREATE TABLE IF NOT EXISTS trades (
                trade_id        TEXT PRIMARY KEY,
                cycle_id        TEXT NOT NULL,
                market_id       TEXT NOT NULL,
                condition_id    TEXT NOT NULL DEFAULT '',
                action          TEXT NOT NULL,
                order_type      TEXT NOT NULL,
                entry_price     REAL NOT NULL,
                sizing_usdc     REAL NOT NULL,
                kelly_f         REAL NOT NULL,
                fees_paid       REAL NOT NULL,
                status          TEXT NOT NULL,
                abort_reason            TEXT,
                shock_guard             INTEGER DEFAULT 0,
                estimated_probability   REAL,
                timestamp_entry         TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS trade_results (
                trade_id            TEXT PRIMARY KEY,
                market_id           TEXT NOT NULL,
                result              TEXT NOT NULL,
                resolution_price    REAL NOT NULL,
                pnl_gross           REAL NOT NULL,
                pnl_net             REAL NOT NULL,
                fees_total          REAL NOT NULL,
                timestamp_resolution TEXT NOT NULL,
                FOREIGN KEY (trade_id) REFERENCES trades(trade_id)
            );

            CREATE TABLE IF NOT EXISTS reflection_reports (
                id          INTEGER PRIMARY KEY AUTOINCREMENT,
                report_md   TEXT NOT NULL,
                trades_window INTEGER NOT NULL,
                created_at  TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS config (
                key     TEXT PRIMARY KEY,
                value   TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS brier_scores (
                trade_id                TEXT PRIMARY KEY,
                estimated_probability   REAL NOT NULL,
                binary_outcome          INTEGER NOT NULL,
                score                   REAL NOT NULL,
                calculated_at           TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS watching (
                market_id       TEXT PRIMARY KEY,
                wait_price      REAL NOT NULL,
                wait_reason     TEXT NOT NULL,
                trigger         TEXT NOT NULL DEFAULT 'SCAN',
                created_at      TEXT NOT NULL,
                updated_at      TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS price_history (
                id              INTEGER PRIMARY KEY AUTOINCREMENT,
                trade_id        TEXT NOT NULL,
                timestamp       TEXT NOT NULL,
                mid_price       REAL NOT NULL,
                best_bid        REAL NOT NULL,
                best_ask        REAL NOT NULL,
                pnl_unrealized  REAL NOT NULL,
                hold_decision   TEXT,
                hold_reason     TEXT,
                FOREIGN KEY (trade_id) REFERENCES trades(trade_id)
            );

            CREATE INDEX IF NOT EXISTS idx_price_history_trade
                ON price_history(trade_id, timestamp);
        """)
    # Migraciones incrementales — idempotentes
    with get_db() as conn:
        existing = {row[1] for row in conn.execute("PRAGMA table_info(trades)")}
        if "condition_id" not in existing:
            conn.execute("ALTER TABLE trades ADD COLUMN condition_id TEXT NOT NULL DEFAULT ''")
            logger.info("trades: migrated — added 'condition_id' column")
        if "domain" not in existing:
            conn.execute("ALTER TABLE trades ADD COLUMN domain TEXT NOT NULL DEFAULT 'default'")
            logger.info("trades: migrated — added 'domain' column")
        if "resolution_date" not in existing:
            conn.execute("ALTER TABLE trades ADD COLUMN resolution_date TEXT")
            logger.info("trades: migrated — added 'resolution_date' column")
        if "market_question" not in existing:
            conn.execute("ALTER TABLE trades ADD COLUMN market_question TEXT NOT NULL DEFAULT ''")
            logger.info("trades: migrated — added 'market_question' column")

    logger.info("SQLite DB initialized at %s", _get_db_path())


# --- Trade Ledger ---

def insert_trade(trade: dict) -> None:
    with get_db() as conn:
        conn.execute("""
            INSERT INTO trades (
                trade_id, cycle_id, market_id, condition_id, action, order_type,
                entry_price, sizing_usdc, kelly_f, fees_paid, status,
                abort_reason, shock_guard, timestamp_entry, estimated_probability,
                domain, resolution_date, market_question
            ) VALUES (
                :trade_id, :cycle_id, :market_id, :condition_id, :action, :order_type,
                :entry_price, :sizing_usdc, :kelly_f, :fees_paid, :status,
                :abort_reason, :shock_guard, :timestamp_entry, :estimated_probability,
                :domain, :resolution_date, :market_question
            )
        """, trade)


def insert_trade_result(result: dict) -> None:
    with get_db() as conn:
        conn.execute("""
            INSERT INTO trade_results VALUES (
                :trade_id, :market_id, :result, :resolution_price,
                :pnl_gross, :pnl_net, :fees_total, :timestamp_resolution
            )
        """, result)


def get_last_n_trade_records(n: int) -> list[sqlite3.Row]:
    with get_db() as conn:
        return conn.execute("""
            SELECT t.*, r.result, r.pnl_net, b.score as brier_score
            FROM trades t
            LEFT JOIN trade_results r ON t.trade_id = r.trade_id
            LEFT JOIN brier_scores b ON t.trade_id = b.trade_id
            ORDER BY t.timestamp_entry DESC
            LIMIT ?
        """, (n,)).fetchall()


# --- Config ---

def set_config(key: str, value: str) -> None:
    with get_db() as conn:
        conn.execute("""
            INSERT INTO config (key, value, updated_at)
            VALUES (?, ?, ?)
            ON CONFLICT(key) DO UPDATE SET value=excluded.value, updated_at=excluded.updated_at
        """, (key, value, datetime.now(UTC).isoformat()))


def get_config(key: str, default: str | None = None) -> str | None:
    with get_db() as conn:
        row = conn.execute("SELECT value FROM config WHERE key = ?", (key,)).fetchone()
        return row["value"] if row else default


# --- Brier Scores ---

def insert_brier_score(trade_id: str, estimated_prob: float, outcome: int, score: float) -> None:
    with get_db() as conn:
        conn.execute("""
            INSERT OR REPLACE INTO brier_scores VALUES (?, ?, ?, ?, ?)
        """, (trade_id, estimated_prob, outcome, score, datetime.now(UTC).isoformat()))


def get_rolling_brier(window: int = 50) -> list[sqlite3.Row]:
    with get_db() as conn:
        return conn.execute("""
            SELECT * FROM brier_scores
            ORDER BY calculated_at DESC
            LIMIT ?
        """, (window,)).fetchall()


# --- Watching Queue ---

def upsert_watching(market_id: str, wait_price: float, wait_reason: str, trigger: str = "SCAN") -> None:
    """Inserta o actualiza un mercado en la cola WATCHING."""
    now = datetime.now(UTC).isoformat()
    with get_db() as conn:
        conn.execute("""
            INSERT INTO watching (market_id, wait_price, wait_reason, trigger, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?)
            ON CONFLICT(market_id) DO UPDATE SET
                wait_price=excluded.wait_price,
                wait_reason=excluded.wait_reason,
                trigger=excluded.trigger,
                updated_at=excluded.updated_at
        """, (market_id, wait_price, wait_reason, trigger, now, now))


def get_watching_markets() -> list[sqlite3.Row]:
    """Devuelve todos los mercados en cola WATCHING."""
    with get_db() as conn:
        return conn.execute(
            "SELECT * FROM watching ORDER BY created_at ASC"
        ).fetchall()


def delete_watching(market_id: str) -> None:
    """Elimina un mercado de la cola WATCHING (resuelto o re-analizado)."""
    with get_db() as conn:
        conn.execute("DELETE FROM watching WHERE market_id = ?", (market_id,))


# --- Reflection Reports ---

def insert_reflection_report(report_md: str, trades_window: int) -> None:
    with get_db() as conn:
        conn.execute("""
            INSERT INTO reflection_reports (report_md, trades_window, created_at)
            VALUES (?, ?, ?)
        """, (report_md, trades_window, datetime.now(UTC).isoformat()))


# --- Price History ---

def insert_price_tick(
    trade_id: str,
    mid_price: float,
    best_bid: float,
    best_ask: float,
    pnl_unrealized: float,
    hold_decision: str | None = None,
    hold_reason: str | None = None,
) -> None:
    """Registra un tick de precio durante el monitoreo de una posición abierta.

    Se llama en cada ciclo de _check_position — ~1 vez por minuto por trade.
    Permite análisis post-facto del comportamiento del mercado y los exits.
    """
    with get_db() as conn:
        conn.execute("""
            INSERT INTO price_history
                (trade_id, timestamp, mid_price, best_bid, best_ask, pnl_unrealized, hold_decision, hold_reason)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """, (trade_id, datetime.now(UTC).isoformat(), mid_price, best_bid, best_ask,
              pnl_unrealized, hold_decision, hold_reason))


def get_price_history(trade_id: str) -> list[sqlite3.Row]:
    """Devuelve la serie temporal completa de precios para un trade."""
    with get_db() as conn:
        return conn.execute("""
            SELECT * FROM price_history
            WHERE trade_id = ?
            ORDER BY timestamp ASC
        """, (trade_id,)).fetchall()
