from __future__ import annotations

import logging
from contextlib import contextmanager
from typing import Generator

import duckdb

from config.settings import settings

logger = logging.getLogger(__name__)

def _get_db_path() -> str:
    if not settings.duckdb_path:
        raise RuntimeError("DUCKDB_PATH not configured. Add it to your .env file.")
    return settings.duckdb_path


@contextmanager
def get_db() -> Generator[duckdb.DuckDBPyConnection, None, None]:
    """Context manager para conexión DuckDB."""
    conn = duckdb.connect(_get_db_path())
    try:
        yield conn
    finally:
        conn.close()


def init_db() -> None:
    """Crea vistas y tablas analíticas si no existen."""
    with get_db() as conn:
        conn.execute("""
            CREATE TABLE IF NOT EXISTS trade_analytics (
                trade_id            VARCHAR PRIMARY KEY,
                market_id           VARCHAR,
                action              VARCHAR,
                regime              VARCHAR,
                entry_price         DOUBLE,
                sizing_usdc         DOUBLE,
                kelly_f             DOUBLE,
                fees_paid           DOUBLE,
                result              VARCHAR,
                pnl_net             DOUBLE,
                brier_score         DOUBLE,
                estimated_prob      DOUBLE,
                market_prob         DOUBLE,
                edge                DOUBLE,
                days_to_resolution  DOUBLE,
                timestamp_entry     TIMESTAMP,
                timestamp_resolution TIMESTAMP
            );
        """)
    logger.info("DuckDB analytics DB initialized at %s", _get_db_path())


def upsert_trade_analytic(record: dict) -> None:
    """Inserta o actualiza un registro en la tabla analítica."""
    with get_db() as conn:
        conn.execute("""
            INSERT OR REPLACE INTO trade_analytics VALUES (
                $trade_id, $market_id, $action, $regime,
                $entry_price, $sizing_usdc, $kelly_f, $fees_paid,
                $result, $pnl_net, $brier_score,
                $estimated_prob, $market_prob, $edge,
                $days_to_resolution, $timestamp_entry, $timestamp_resolution
            )
        """, record)


def get_sharpe_rolling(window: int = 20) -> float | None:
    """Sharpe ratio sobre los últimos N trades resueltos."""
    with get_db() as conn:
        result = conn.execute(f"""
            WITH recent AS (
                SELECT pnl_net
                FROM trade_analytics
                WHERE result IN ('WIN', 'LOSS')
                ORDER BY timestamp_resolution DESC
                LIMIT {window}
            )
            SELECT
                AVG(pnl_net) / NULLIF(STDDEV(pnl_net), 0) AS sharpe
            FROM recent
        """).fetchone()
        return result[0] if result else None


def get_max_drawdown(window: int = 20) -> float | None:
    """Max drawdown acumulado sobre los últimos N trades."""
    with get_db() as conn:
        result = conn.execute(f"""
            WITH recent AS (
                SELECT pnl_net,
                       timestamp_resolution,
                       SUM(pnl_net) OVER (ORDER BY timestamp_resolution) AS cumulative,
                       ROW_NUMBER() OVER (ORDER BY timestamp_resolution) AS rn
                FROM trade_analytics
                WHERE result IN ('WIN', 'LOSS')
                ORDER BY timestamp_resolution DESC
                LIMIT {window}
            ),
            peaks AS (
                SELECT cumulative,
                       MAX(cumulative) OVER (ORDER BY rn) AS peak
                FROM recent
            )
            SELECT MIN(cumulative - peak) AS max_drawdown
            FROM peaks
        """).fetchone()
        return result[0] if result else None


def get_regime_performance() -> list[dict]:
    """PnL medio y win rate agrupados por régimen de mercado."""
    with get_db() as conn:
        rows = conn.execute("""
            SELECT
                regime,
                COUNT(*) AS n_trades,
                AVG(CASE WHEN result = 'WIN' THEN 1.0 ELSE 0.0 END) AS win_rate,
                AVG(pnl_net) AS avg_pnl,
                AVG(brier_score) AS avg_brier
            FROM trade_analytics
            WHERE result IN ('WIN', 'LOSS')
            GROUP BY regime
        """).fetchall()
        return [dict(zip([d[0] for d in conn.description], row)) for row in rows]
