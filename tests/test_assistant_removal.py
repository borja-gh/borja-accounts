import importlib.util
import json
from pathlib import Path
import sqlite3
import sys

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from application.use_cases.create_account import CreateAccountUseCase
from domain.services.ledger import LedgerService
from infrastructure.persistence.sqlite.repository import SQLiteMovementRepository


LEGACY_SCHEMA = """
CREATE TABLE IF NOT EXISTS assistant_saved_queries (
    id TEXT NOT NULL PRIMARY KEY,
    title TEXT NOT NULL,
    prompt TEXT NOT NULL,
    sql TEXT NOT NULL,
    scope_json TEXT NOT NULL,
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_assistant_saved_queries_created
    ON assistant_saved_queries(created_at DESC);

CREATE TABLE IF NOT EXISTS assistant_pending_queries (
    id TEXT NOT NULL PRIMARY KEY,
    title TEXT NOT NULL,
    prompt TEXT NOT NULL,
    sql TEXT NOT NULL,
    scope_json TEXT NOT NULL,
    mode TEXT NOT NULL CHECK (mode IN ('read', 'write')),
    status TEXT NOT NULL CHECK (status IN ('executing', 'executed', 'failed', 'confirmation_required')),
    error TEXT,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_assistant_pending_queries_expires
    ON assistant_pending_queries(expires_at);

CREATE TABLE IF NOT EXISTS assistant_preferences (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    startup_mode TEXT NOT NULL CHECK (startup_mode IN ('enabled', 'disabled', 'ask')),
    project TEXT NOT NULL
);
"""

LEGACY_TABLES = ("assistant_saved_queries", "assistant_pending_queries", "assistant_preferences")
REMOVED_ROUTES = [
    ("POST", "/api/assistant"),
    ("GET", "/api/assistant/status"),
    ("PUT", "/api/assistant/preferences"),
    ("PUT", "/api/assistant/session"),
    ("POST", "/api/assistant/pending/legacy/save"),
    ("POST", "/api/assistant/pending/legacy/execute"),
    ("GET", "/api/assistant/saved"),
    ("POST", "/api/assistant/saved"),
    ("PUT", "/api/assistant/saved/legacy"),
    ("POST", "/api/assistant/saved/legacy/execute"),
    ("DELETE", "/api/assistant/saved/legacy"),
]


def load_app(monkeypatch, db_path):
    monkeypatch.setenv("BORJA_ACCOUNTS_DB", str(db_path))
    spec = importlib.util.spec_from_file_location(
        "app_assistant_removal_test", Path(__file__).resolve().parents[1] / "app/main.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return TestClient(module.app)


def test_fresh_database_does_not_create_assistant_tables(tmp_path, monkeypatch):
    db_path = tmp_path / "fresh.sqlite3"
    client = load_app(monkeypatch, db_path)

    assert client.get("/api/accounts").json() == []
    with sqlite3.connect(db_path) as connection:
        tables = {row[0] for row in connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'")}
    assert tables.isdisjoint(LEGACY_TABLES)
    assert client.get("/openapi.json").status_code == 404
    assert client.get("/docs").status_code == 404
    assert client.get("/redoc").status_code == 404


@pytest.mark.parametrize("method,path", REMOVED_ROUTES)
def test_removed_routes_return_404(tmp_path, monkeypatch, method, path):
    client = load_app(monkeypatch, tmp_path / "routes.sqlite3")

    assert client.request(method, path, json={}).status_code == 404


def test_legacy_database_preserves_inactive_queries_and_financial_data(tmp_path, monkeypatch):
    db_path = tmp_path / "legacy.sqlite3"
    repository = SQLiteMovementRepository(str(db_path))
    account = CreateAccountUseCase(repository, LedgerService()).execute(
        {"name": "Synthetic legacy cash", "kind": "CASH", "initialBalance": 123.45}
    )
    repository.update_account_view(account.id, ["assistant", "overview", "movement_total"])
    with sqlite3.connect(db_path) as connection:
        connection.executescript(LEGACY_SCHEMA)
        connection.execute(
            "INSERT INTO assistant_saved_queries VALUES (?, ?, ?, ?, ?, ?)",
            ("saved", "Synthetic saved", "Synthetic question", "SELECT * FROM movements", "{}", "2000-01-01"),
        )
        connection.execute(
            "INSERT INTO assistant_pending_queries VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            ("pending", "Synthetic write", "Synthetic question", "DELETE FROM movements", "{}", "write", "confirmation_required", None, "2000-01-01", "2000-01-02"),
        )
        connection.execute("INSERT INTO assistant_preferences VALUES (1, 'enabled', 'synthetic-project')")
        financial_before = connection.execute("SELECT * FROM movements").fetchall()
        historical_before = {table: connection.execute(f"SELECT * FROM {table}").fetchall() for table in LEGACY_TABLES}
        schema_before = connection.execute("SELECT * FROM sqlite_master WHERE name LIKE '%assistant%' ORDER BY name").fetchall()

    client = load_app(monkeypatch, db_path)
    accounts = client.get("/api/accounts").json()
    assert accounts[0]["id"] == account.id
    assert accounts[0]["saldo"] == 123.45
    assert accounts[0]["theme"] == account.theme
    assert accounts[0]["visiblePanels"] == ["assistant", "overview", "movement_total"]
    assert client.get(f"/api/data/{account.id}").status_code == 200
    saved = client.put(f"/api/accounts/{account.id}/view", json={"visiblePanels": accounts[0]["visiblePanels"]})
    assert saved.status_code == 200
    assert saved.json()["visiblePanels"] == ["overview", "movement_total"]
    for method, path in REMOVED_ROUTES:
        assert client.request(method, path, json={}).status_code == 404

    restarted = load_app(monkeypatch, db_path)
    assert restarted.get("/api/accounts").json()[0]["visiblePanels"] == ["overview", "movement_total"]
    with sqlite3.connect(db_path) as connection:
        assert connection.execute("SELECT * FROM movements").fetchall() == financial_before
        assert json.loads(connection.execute("SELECT visible_panels FROM accounts").fetchone()[0]) == ["overview", "movement_total"]
        assert {table: connection.execute(f"SELECT * FROM {table}").fetchall() for table in LEGACY_TABLES} == historical_before
        assert connection.execute("SELECT * FROM sqlite_master WHERE name LIKE '%assistant%' ORDER BY name").fetchall() == schema_before
