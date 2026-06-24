"""Tests para la tabla watching — cola de WAITs para re-análisis futuro."""
import pytest
import os

from infrastructure.db.sqlite import (
    init_db,
    upsert_watching,
    get_watching_markets,
    delete_watching,
)


@pytest.fixture(autouse=True)
def fresh_db(tmp_path):
    """Usa una DB temporal aislada por test."""
    db_path = str(tmp_path / "test.db")
    os.environ["SQLITE_PATH"] = db_path
    init_db()
    yield
    if os.path.exists(db_path):
        os.remove(db_path)


# ---------------------------------------------------------------------------
# Inserción y lectura
# ---------------------------------------------------------------------------

class TestUpsertWatching:
    def test_insert_new_market(self):
        upsert_watching("mkt-1", wait_price=0.45, wait_reason="Low confidence")
        rows = get_watching_markets()
        assert len(rows) == 1
        assert rows[0]["market_id"] == "mkt-1"
        assert rows[0]["wait_price"] == pytest.approx(0.45)

    def test_default_trigger_is_scan(self):
        upsert_watching("mkt-1", wait_price=0.45, wait_reason="Low confidence")
        rows = get_watching_markets()
        assert rows[0]["trigger"] == "SCAN"

    def test_custom_trigger_stored(self):
        upsert_watching("mkt-1", wait_price=0.45, wait_reason="Re-analysis", trigger="WATCHING")
        rows = get_watching_markets()
        assert rows[0]["trigger"] == "WATCHING"

    def test_insert_multiple_markets(self):
        upsert_watching("mkt-1", 0.30, "reason A")
        upsert_watching("mkt-2", 0.60, "reason B")
        upsert_watching("mkt-3", 0.20, "reason C")
        rows = get_watching_markets()
        assert len(rows) == 3


# ---------------------------------------------------------------------------
# Upsert — actualización de mercado existente
# ---------------------------------------------------------------------------

class TestUpsertUpdatesExisting:
    def test_upsert_updates_price_on_conflict(self):
        upsert_watching("mkt-1", wait_price=0.45, wait_reason="Initial")
        upsert_watching("mkt-1", wait_price=0.55, wait_reason="Updated")
        rows = get_watching_markets()
        assert len(rows) == 1
        assert rows[0]["wait_price"] == pytest.approx(0.55)
        assert rows[0]["wait_reason"] == "Updated"

    def test_upsert_updates_trigger_on_conflict(self):
        upsert_watching("mkt-1", wait_price=0.45, wait_reason="x", trigger="SCAN")
        upsert_watching("mkt-1", wait_price=0.45, wait_reason="x", trigger="MOMENTUM")
        rows = get_watching_markets()
        assert rows[0]["trigger"] == "MOMENTUM"


# ---------------------------------------------------------------------------
# Eliminación
# ---------------------------------------------------------------------------

class TestDeleteWatching:
    def test_delete_removes_market(self):
        upsert_watching("mkt-1", 0.45, "reason")
        delete_watching("mkt-1")
        rows = get_watching_markets()
        assert len(rows) == 0

    def test_delete_nonexistent_is_silent(self):
        delete_watching("nonexistent-id")  # no debe lanzar excepción

    def test_delete_only_removes_target(self):
        upsert_watching("mkt-1", 0.45, "reason A")
        upsert_watching("mkt-2", 0.60, "reason B")
        delete_watching("mkt-1")
        rows = get_watching_markets()
        assert len(rows) == 1
        assert rows[0]["market_id"] == "mkt-2"


# ---------------------------------------------------------------------------
# Cola vacía
# ---------------------------------------------------------------------------

class TestEmptyQueue:
    def test_empty_queue_returns_empty_list(self):
        rows = get_watching_markets()
        assert rows == []
