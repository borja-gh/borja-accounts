import json
import os
import runpy
import select
import socket
import sqlite3
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from pathlib import Path
from threading import Barrier
from uuid import uuid4

import pytest
import httpx
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.agent_admin import create_agent_admin_router
from app.agent_api import create_agent_api
from application.use_cases.add_movement import AddMovementUseCase
from application.use_cases.create_portfolio_holding import CreatePortfolioHoldingUseCase
from application.use_cases.transfer_between_accounts import TransferBetweenAccountsUseCase
from application.use_cases.update_portfolio_holding import UpdatePortfolioHoldingUseCase
from domain.entities import Account, Movement
from domain.services.ledger import LedgerService
from domain.value_objects import AccountKind
from infrastructure.persistence.sqlite.agent_tokens import AgentTokenRepository, PERMISSIONS
from infrastructure.persistence.sqlite.repository import SQLiteMovementRepository


@pytest.fixture
def api(tmp_path):
    repository = SQLiteMovementRepository(str(tmp_path / "test.db"))
    repository.create_account(Account("cash", "Synthetic cash", AccountKind.CASH))
    repository.create_account(Account("other", "Hidden account", AccountKind.CASH))
    owner = FastAPI()
    owner.include_router(create_agent_admin_router(repository))
    owner.mount("/api/v1", create_agent_api(repository))
    client = TestClient(owner, base_url="http://127.0.0.1:8001")
    token = AgentTokenRepository(repository).issue(
        "Synthetic agent", {"cash": sorted(PERMISSIONS)}, datetime.now(timezone.utc) + timedelta(days=1),
    )
    client.headers["Authorization"] = "Bearer " + token["secret"]
    return client, repository, token


def create(client, key="first", **overrides):
    return client.post("/api/v1/accounts/cash/movements", headers={"Idempotency-Key": key}, json={
        "type": "Gasto", "concept": "Synthetic groceries", "amount": 10,
        "occurred_at": "2025-01-03T12:00:00.123456", **overrides,
    })


@pytest.mark.parametrize("method", ["PUT", "DELETE"])
def test_owner_cannot_mutate_an_index_shifted_by_a_backdated_agent_movement(tmp_path, monkeypatch, method):
    monkeypatch.setenv("BORJA_ACCOUNTS_DB", str(tmp_path / "owner.db"))
    app_path = Path(__file__).resolve().parents[1] / "app/main.py"
    owner = runpy.run_path(str(app_path))["app"]
    with TestClient(owner, base_url="http://127.0.0.1:8001") as client:
        assert client.post("/api/accounts", json={"name": "Cash", "kind": "CASH"}).status_code == 200
        data_url = "/api/data/cash?include_identity=true"
        owner_url = "/api/movimiento/cash"
        original = {"tipo": "Gasto", "concepto": "Original", "total": 10, "fecha": "2025-01-03T12:00:00"}
        assert client.post(owner_url, json=original).status_code == 200
        issued = client.post("/api/agent-tokens", json={
            "name": "Synthetic agent", "grants": {"cash": ["movements:create"]},
            "expires_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat(),
        })
        assert issued.status_code == 201
        selected = client.get(data_url).json()[0]
        client.headers["Authorization"] = "Bearer " + issued.json()["secret"]
        assert create(client, concept="Backdated", occurred_at="2025-01-01T12:00:00").status_code == 201
        del client.headers["Authorization"]

        def mutate(row):
            headers = {"If-Match": row["_etag"]}
            idx = row["_idx"]
            if method == "PUT":
                return client.put(owner_url, json={**original, "total": 12, "idx": idx}, headers=headers)
            return client.delete(f"{owner_url}/{idx}", headers=headers)

        assert mutate(selected).status_code == 412
        backdated, current = client.get(data_url).json()
        assert (backdated["Concepto"], current["Concepto"], current["Total"]) == ("Backdated", "Original", 10)
        assert current["_idx"] != selected["_idx"]
        assert mutate(current).status_code == 200
        rows = client.get(data_url).json()
        assert rows[0]["Concepto"] == "Backdated"
        assert [row["Total"] for row in rows] == ([10, 12] if method == "PUT" else [10])


def test_scoped_accounts_and_operation_permissions(api):
    client, repository, _ = api
    result = client.get("/api/v1/accounts").json()
    assert [a["id"] for a in result] == ["cash"]
    assert "balance" not in result[0]
    assert set(result[0]["permissions"]) == PERMISSIONS
    for path in ["movements", "concepts", "balance", "expenses"]:
        assert client.get("/api/v1/accounts/other/" + path).status_code == 403
        assert client.get("/api/v1/accounts/missing/" + path).status_code == 403
    token = AgentTokenRepository(repository).issue(
        "Read movements", {"cash": ["movements:read"]}, datetime.now(timezone.utc) + timedelta(days=1),
    )
    client.headers["Authorization"] = "Bearer " + token["secret"]
    assert client.get("/api/v1/accounts/cash/movements").status_code == 200
    assert client.get("/api/v1/accounts/cash/balance").status_code == 403
    assert client.get("/api/v1/accounts/cash/expenses").status_code == 403
    assert create(client).status_code == 403


def test_create_idempotent_and_no_balance_leak(api):
    client, repository, token = api
    first = create(client)
    assert first.status_code == 201, first.text
    assert set(first.json()) == {"id", "version"}
    assert create(client).json() == first.json()
    assert create(client, amount=20).status_code == 409
    assert len(repository.load("cash")) == 1
    assert repository.load("cash")[0].occurred_at.microsecond == 123456
    with repository._connect() as conn:
        assert conn.execute("SELECT count(*) FROM agent_audit").fetchone()[0] == 1
        assert conn.execute("SELECT token_id FROM agent_audit").fetchone()[0] == token["id"]
        assert token["secret"] not in json.dumps(conn.execute("SELECT * FROM agent_tokens").fetchall())
    another = AgentTokenRepository(repository).issue(
        "Independent", {"cash": ["movements:create"]}, datetime.now(timezone.utc) + timedelta(days=1),
    )
    client.headers["Authorization"] = "Bearer " + another["secret"]
    assert create(client).status_code == 201
    assert len(repository.load("cash")) == 2


def test_patch_version_conflict_and_removed_field_rejected(api):
    client, repository, _ = api
    first = create(client).json()
    second = create(client, "second").json()
    path = "/api/v1/accounts/cash/movements/" + first["id"]
    current = client.get(path)
    assert client.patch(path, json={"amount": 12}).status_code == 428
    assert client.patch(path, headers={"If-Match": current.headers["etag"]}, json={"recurrent": True}).status_code == 422
    updated = client.patch(path, headers={"If-Match": current.headers["etag"]}, json={"amount": 12})
    assert updated.status_code == 200, updated.text
    assert next(m for m in repository.load("cash") if str(m.id) == second["id"]).amount == 10
    assert client.patch(path, headers={"If-Match": current.headers["etag"]}, json={"amount": 13}).status_code == 412
    fresh = client.get(path)
    AddMovementUseCase(SQLiteMovementRepository(repository.db_path), LedgerService()).execute(
        "cash", {"tipo": "Ingreso", "concepto": "UI synthetic", "total": 50, "fecha": "2025-01-04"},
    )
    assert client.patch(path, headers={"If-Match": fresh.headers["etag"]}, json={"amount": 14}).status_code == 412


def test_filters_individual_and_expenses_are_read_only(api):
    client, repository, _ = api
    movement = create(client).json()
    assert create(client, "refund", type="Devolución", amount=3).status_code == 201
    before = sqlite3.connect(repository.db_path).iterdump()
    before = "\n".join(before)
    response = client.get("/api/v1/accounts/cash/movements", params={
        "limit": 1, "offset": 0, "type": "Gasto", "concept": "Synthetic groceries",
        "date_from": "2025-01-01T00:00:00", "date_to": "2025-01-31T23:59:59",
    })
    assert response.status_code == 200
    assert response.json()["total"] == 1
    assert "balance" not in response.json()["items"][0]
    assert client.get("/api/v1/accounts/cash/movements/" + movement["id"]).status_code == 200
    assert client.get("/api/v1/accounts/other/movements/" + movement["id"]).status_code == 403
    assert client.get("/api/v1/accounts/cash/movements/" + str(uuid4())).status_code == 404
    assert client.get("/api/v1/accounts/cash/balance").json()["balance"] == -7
    assert client.get("/api/v1/accounts/cash/expenses").json()["total"] == 7
    assert before == "\n".join(sqlite3.connect(repository.db_path).iterdump())


def test_concept_catalog_groups_visible_history_by_type(api):
    client, repository, _ = api
    for key, fields in [
        ("groceries", {"subconcept": "Market"}),
        ("groceries-repeat", {"subconcept": "Market"}),
        ("groceries-other", {"subconcept": "Bakery"}),
        ("coffee", {"concept": "Synthetic coffee"}),
        ("income", {"type": "Ingreso", "subconcept": "Sale"}),
    ]:
        assert create(client, key, **fields).status_code == 201
    for origin, target in [("other", "cash"), ("cash", "other")]:
        TransferBetweenAccountsUseCase(repository, LedgerService(), {"cash", "other"}).execute({
            "origen": origin, "destino": target, "total": 20, "fecha": "2025-01-04", "subconcepto": "Hidden note",
        })

    read_token = AgentTokenRepository(repository).issue(
        "Catalog reader", {"cash": ["movements:read"]}, datetime.now(timezone.utc) + timedelta(days=1),
    )
    client.headers["Authorization"] = "Bearer " + read_token["secret"]
    path = "/api/v1/accounts/cash/concepts"
    expected = [
        {"type": "Gasto", "concepts": [
            {"concept": "Synthetic coffee", "subconcepts": []},
            {"concept": "Synthetic groceries", "subconcepts": ["Bakery", "Market"]},
        ]},
        {"type": "Ingreso", "concepts": [{"concept": "Synthetic groceries", "subconcepts": ["Sale"]}]},
    ]
    with sqlite3.connect(repository.db_path) as db:
        before = list(db.iterdump())
        response = client.get(path)
        assert response.status_code == 200
        assert response.json() == expected
        assert client.get(path, params={"type": "Ingreso"}).json() == expected[1:]
        assert client.get(path, params={"type": "Nómina"}).json() == []
        assert client.get(path, params={"type": "Transferencia"}).json() == []
        assert list(db.iterdump()) == before

    write_token = AgentTokenRepository(repository).issue(
        "Write only", {"cash": ["movements:create", "movements:update"]}, datetime.now(timezone.utc) + timedelta(days=1),
    )
    client.headers["Authorization"] = "Bearer " + write_token["secret"]
    assert client.get(path).status_code == 403
    del client.headers["Authorization"]
    assert client.get(path).status_code == 401


def test_investment_balance_kind_rules_and_no_synthetic_writes(api):
    client, repository, _ = api
    repository.create_account(Account("investment", "Synthetic investment", AccountKind.INVESTMENT),
                              Movement("investment", datetime(2025, 1, 1), "Saldo Inicial", "Opening", 1000, 1000))
    holding = CreatePortfolioHoldingUseCase(repository, LedgerService()).execute("investment", {
        "portfolio": "Synthetic portfolio", "ticker": "SYN", "shares": 4, "price": 100,
        "buyCommission": 1.50, "fecha": "2025-01-02",
    })
    token = AgentTokenRepository(repository).issue(
        "Investment", {"investment": sorted(PERMISSIONS)}, datetime.now(timezone.utc) + timedelta(days=1),
    )
    client.headers["Authorization"] = "Bearer " + token["secret"]
    base = "/api/v1/accounts/investment"
    assert client.get(base + "/balance").json()["balance"] == 1000
    before = len(repository.load("investment"))
    rows = client.get(base + "/movements").json()["items"]
    assert len(rows) == before
    assert not any(row["concept"] == "Synthetic portfolio" for row in rows)
    persisted = next(row for row in rows if row["type"] == "Inversión")
    assert persisted["amount"] == 401.50
    assert client.patch(base + "/movements/" + persisted["id"], json={"amount": 2}).status_code == 409
    for kind in ["Devolución", "Nómina"]:
        response = client.post(base + "/movements", headers={"Idempotency-Key": str(uuid4())}, json={
            "type": kind, "concept": "Synthetic", "amount": 5, "occurred_at": "2025-01-03T10:00:00",
        })
        assert response.status_code == 400
    assert len(repository.load("investment")) == before
    assert repository.list_portfolio_holdings("investment")[0].id == holding["id"]
    UpdatePortfolioHoldingUseCase(repository, LedgerService()).execute("investment", holding["id"], {
        "closePrice": 121.005, "saleCommission": 2.25, "fecha": "2025-01-04",
    })
    assert client.get(base + "/balance").json()["balance"] == 1080.27
    sale = next(row for row in client.get(base + "/movements").json()["items"] if row["type"] == "Inversión_r")
    assert (sale["amount"], sale["editable"]) == (481.77, False)
    assert "saleCommission" not in sale
    assert client.patch(base + "/movements/" + sale["id"], json={"amount": 2}).status_code == 409
    assert client.get(base + "/holdings/closed").status_code == 200


def test_finite_input_cannot_overflow_ledger(api):
    client, repository, _ = api
    assert create(client, type="Ingreso", amount=1e308).status_code == 201
    assert create(client, "overflow", type="Ingreso", amount=1e308).status_code == 422
    assert len(repository.load("cash")) == 1


def test_refunds_need_no_source_and_keep_their_own_concept(api):
    client, repository, _ = api
    refund = create(client, type="Devolución", concept="Coche", subconcept="Seguro", amount=15)
    assert refund.status_code == 201
    movement = create(client, "source").json()
    assert create(client, "refund", type="Devolución").status_code == 201
    path = "/api/v1/accounts/cash/movements/" + movement["id"]
    current = client.get(path)
    assert client.patch(path, headers={"If-Match": current.headers["etag"]}, json={"type": "Devolución"}).status_code == 200
    expenses = client.get("/api/v1/accounts/cash/expenses").json()
    assert expenses["total"] == -35
    assert {"concept": "Coche", "net_expense": -15} in expenses["concepts"]
    assert len(repository.load("cash")) == 3


@pytest.mark.parametrize("data", [
    {"amount": 0}, {"amount": -1}, {"amount": "NaN"}, {"amount": "Infinity"}, {"amount": True},
    {"occurred_at": "NaT"}, {"occurred_at": "2025-01-01T00:00:00Z"}, {"occurred_at": "9999-01-01T00:00:00"},
    {"type": "Transferencia"}, {"concept": " "}, {"balance": 100}, {"recurrent": "false"},
])
def test_invalid_create(api, data):
    client, repository, _ = api
    assert create(client, **data).status_code == 422
    assert not repository.load("cash")


def test_initial_linked_and_synthetic_protection(api):
    client, repository, _ = api
    repository.save("cash", [Movement("cash", datetime(2025, 1, 1), "Saldo Inicial", "Synthetic opening", 100, 100)])
    TransferBetweenAccountsUseCase(repository, LedgerService(), {"cash", "other"}).execute({
        "origen": "other", "destino": "cash", "total": 20, "fecha": "2025-01-02", "subconcepto": "Hidden note",
    })
    for row in client.get("/api/v1/accounts/cash/movements").json()["items"]:
        path = "/api/v1/accounts/cash/movements/" + row["id"]
        assert client.patch(path, headers={"If-Match": '"' + row["version"] + '"'}, json={"amount": 30}).status_code == 409
        if row["type"] == "Ingreso":
            assert row["concept"] is None and row["subconcept"] is None
            assert "Hidden" not in json.dumps(row)
    assert client.patch("/api/v1/accounts/cash/movements/" + str(uuid4()), json={"amount": 2}).status_code == 404
    assert client.delete("/api/v1/accounts/cash/movements/" + str(uuid4())).status_code == 404


def test_revocation_expiry_and_slug_recreation(api):
    client, repository, token = api
    assert client.post(f"/api/agent-tokens/{token['id']}/revoke").status_code == 204
    assert client.get("/api/v1/accounts").status_code == 401
    assert create(client).status_code == 401
    active = AgentTokenRepository(repository).issue(
        "Synthetic second", {"cash": ["movements:read"]}, datetime.now(timezone.utc) + timedelta(hours=1),
    )
    client.headers["Authorization"] = "Bearer " + active["secret"]
    repository.delete_account("cash")
    repository.create_account(Account("cash", "Recreated", AccountKind.CASH))
    assert client.get("/api/v1/accounts").json() == []
    assert client.get("/api/v1/accounts/cash/movements").status_code == 403
    with repository._connect() as conn:
        conn.execute("UPDATE agent_tokens SET expires_at = ? WHERE id = ?", ("2000-01-01T00:00:00+00:00", active["id"]))
    assert client.get("/api/v1/accounts").status_code == 401


def test_owner_host_origin_and_one_time_secret(api):
    client, _, _ = api
    body = {"name": "Admin synthetic", "grants": {"cash": ["movements:read"]},
            "expires_at": (datetime.now(timezone.utc) + timedelta(days=1)).isoformat()}
    for headers in [{"Host": "evil.example"}, {"Origin": "https://evil.example"},
                    {"Origin": "http://localhost:8001"}, {"Sec-Fetch-Site": "cross-site"},
                    {"Origin": "http://127.0.0.1:8002"}]:
        assert client.post("/api/agent-tokens", json=body, headers=headers).status_code == 403
    created = client.post("/api/agent-tokens", json=body, headers={"Origin": "http://127.0.0.1:8001"})
    assert created.status_code == 201, created.text
    assert "secret" in created.json()
    assert "secret" not in client.get("/api/agent-tokens").text
    assert "secret_hash" not in client.get("/api/agent-tokens").text
    assert client.post("/api/agent-tokens", json={**body, "grants": {"*": ["movements:read"]}}).status_code == 404
    assert client.post("/api/agent-tokens", json={**body, "grants": {"cash": ["*"]}}).status_code == 422


def test_concurrent_api_ui_and_idempotent_retry(api):
    client, repository, _ = api
    barrier = Barrier(8)

    def write(index):
        barrier.wait()
        if index % 2:
            repo = SQLiteMovementRepository(repository.db_path)
            AddMovementUseCase(repo, LedgerService()).execute(
                "cash", {"tipo": "Ingreso", "concepto": "UI", "total": 5, "fecha": "2025-01-01"},
            )
        else:
            response = create(client, "retry", type="Ingreso", amount=5)
            assert response.status_code == 201, response.text

    with ThreadPoolExecutor(max_workers=8) as pool:
        list(pool.map(write, range(8)))
    movements = repository.load("cash")
    assert len(movements) == 5
    assert movements[-1].balance == 25
    assert len({m.id for m in movements}) == 5


def test_simultaneous_patch_one_winner(api):
    client, repository, _ = api
    movement = create(client).json()
    path = "/api/v1/accounts/cash/movements/" + movement["id"]
    etag = client.get(path).headers["etag"]
    barrier = Barrier(2)

    def edit(amount):
        barrier.wait()
        return client.patch(path, headers={"If-Match": etag}, json={"amount": amount}).status_code

    with ThreadPoolExecutor(max_workers=2) as pool:
        assert sorted(pool.map(edit, [12, 14])) == [200, 412]
    assert len(repository.load("cash")) == 1


def test_old_database_migration_and_restart(tmp_path):
    path = str(tmp_path / "legacy.db")
    movement_id = str(uuid4())
    with sqlite3.connect(path) as conn:
        conn.executescript("""
            CREATE TABLE accounts (id TEXT PRIMARY KEY, name TEXT, kind TEXT, currency TEXT);
            CREATE TABLE movements (id TEXT PRIMARY KEY, account_id TEXT, occurred_at TEXT,
                                   type TEXT, concept TEXT, amount REAL, balance REAL);
            INSERT INTO accounts VALUES ('legacy', 'Synthetic legacy', 'CASH', 'EUR');
        """)
        conn.execute("INSERT INTO movements VALUES (?, 'legacy', '2025-01-01 10:00:00.123456', 'Ingreso', 'Old synthetic', 20, 20)", (movement_id,))
    repository = SQLiteMovementRepository(path)
    assert repository.load("legacy")[0].balance == 20
    assert AgentTokenRepository(repository).version(movement_id) == "1"
    assert SQLiteMovementRepository(path).load("legacy")[0].occurred_at.microsecond == 123456


def test_transaction_rolls_back_both_transfer_legs(api, monkeypatch):
    _, repository, _ = api
    original = repository._replace_movements

    def fail(conn, account_id, movements):
        original(conn, account_id, movements)
        if account_id == "other":
            raise RuntimeError("Injected synthetic failure")

    monkeypatch.setattr(repository, "_replace_movements", fail)
    with pytest.raises(RuntimeError):
        TransferBetweenAccountsUseCase(repository, LedgerService(), {"cash", "other"}).execute({
            "origen": "cash", "destino": "other", "total": 20, "fecha": "2025-01-02",
        })
    assert not repository.load("cash") and not repository.load("other")


def test_agent_write_does_not_backfill_another_account(api):
    client, repository, _ = api
    with repository.transaction(legacy_transfer_backfill=False):
        repository.save("other", [Movement("other", datetime(2025, 1, 3), "Transferencia", "A cash", 10, -10)])
    assert create(client, type="Ingreso", concept="Desde other").status_code == 201
    assert repository.load("other")[0].transfer_link_id is None
    assert repository.load("cash")[0].transfer_link_id is None


def test_concurrent_migration_of_same_legacy_database(tmp_path):
    path = str(tmp_path / "concurrent-legacy.db")
    with sqlite3.connect(path) as conn:
        conn.executescript("""
            CREATE TABLE accounts (id TEXT PRIMARY KEY, name TEXT, kind TEXT, currency TEXT);
            CREATE TABLE movements (id TEXT PRIMARY KEY, account_id TEXT, occurred_at TEXT,
                                   type TEXT, concept TEXT, amount REAL, balance REAL);
            INSERT INTO accounts VALUES ('legacy', 'Synthetic legacy', 'CASH', 'EUR');
        """)
    barrier = Barrier(4)

    def initialize(_):
        barrier.wait()
        return SQLiteMovementRepository(path).get_account("legacy").name

    with ThreadPoolExecutor(max_workers=4) as pool:
        assert list(pool.map(initialize, range(4))) == ["Synthetic legacy"] * 4


def test_audit_failure_rolls_back_movement_and_idempotency(api):
    client, repository, _ = api
    with repository._connect() as conn:
        conn.executescript("""
            CREATE TRIGGER reject_audit BEFORE INSERT ON agent_audit
            BEGIN SELECT RAISE(ABORT, 'Synthetic audit failure'); END;
        """)
    with pytest.raises(sqlite3.IntegrityError, match="Synthetic audit failure"):
        create(client)
    assert repository.load("cash") == []
    with repository._connect() as conn:
        assert conn.execute("SELECT count(*) FROM agent_idempotency").fetchone()[0] == 0
        assert conn.execute("SELECT count(*) FROM agent_movement_versions").fetchone()[0] == 0


def test_http_api_and_ui_write_in_separate_processes(api, tmp_path):
    _, repository, token = api
    with socket.socket() as listener:
        listener.bind(("127.0.0.1", 0))
        port = listener.getsockname()[1]
    env = {**os.environ, "BORJA_ACCOUNTS_DB": repository.db_path}
    url = f"http://127.0.0.1:{port}"
    writer_code = """
import os, sys, time
from application.use_cases.add_movement import AddMovementUseCase
from domain.services.ledger import LedgerService
from infrastructure.persistence.sqlite.repository import SQLiteMovementRepository
repository = SQLiteMovementRepository(os.environ['BORJA_ACCOUNTS_DB'])
print('ready', flush=True)
sys.stdin.readline()
for i in range(20):
    AddMovementUseCase(repository, LedgerService()).execute('cash', {
        'tipo': 'Ingreso', 'concepto': 'Synthetic UI', 'total': 5, 'fecha': '2025-01-03T12:00:00.123456',
    })
    time.sleep(.005)
"""
    writer = None
    with (tmp_path / "server.log").open("w") as log:
        server = subprocess.Popen([sys.executable, "-m", "uvicorn", "app.agent_api_server:app",
                                   "--host", "127.0.0.1", "--port", str(port)], env=env, stdout=log, stderr=log)
        try:
            with httpx.Client(base_url=url, timeout=5) as client:
                for _ in range(200):
                    assert server.poll() is None, (tmp_path / "server.log").read_text()
                    try:
                        if client.get("/api/v1/openapi.json").status_code == 401:
                            break
                    except httpx.ConnectError:
                        pass
                    time.sleep(.02)
                else:
                    pytest.fail("Standalone API did not become ready")
                assert client.get("/api/agent-tokens").status_code == 404
                writer = subprocess.Popen([sys.executable, "-c", writer_code], env=env,
                                          stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)
                assert select.select([writer.stdout], [], [], 10)[0], "UI writer did not become ready"
                assert writer.stdout.readline().strip() == "ready"
                writer.stdin.write("start\n")
                writer.stdin.flush()
                for index in range(20):
                    response = client.post("/api/v1/accounts/cash/movements", headers={
                        "Authorization": "Bearer " + token["secret"], "Idempotency-Key": str(index),
                    }, json={"type": "Ingreso", "concept": "Synthetic API", "amount": 5,
                             "occurred_at": "2025-01-03T12:00:00.123456"})
                    assert response.status_code == 201, response.text
                _, error = writer.communicate(timeout=10)
                assert writer.returncode == 0, error
        finally:
            if writer and writer.poll() is None:
                writer.terminate()
                writer.communicate(timeout=5)
            server.terminate()
            server.wait(timeout=5)
    movements = repository.load("cash")
    assert len(movements) == 40
    assert movements[-1].balance == 200
    assert all(m.occurred_at.microsecond == 123456 for m in movements)


def test_standalone_listener_surface_and_no_gemini(tmp_path):
    code = """
import os, sys
from datetime import datetime, timedelta, timezone
from fastapi.testclient import TestClient
from app.agent_api_server import app
from domain.entities import Account
from domain.value_objects import AccountKind
from infrastructure.persistence.sqlite.agent_tokens import AgentTokenRepository, PERMISSIONS
from infrastructure.persistence.sqlite.repository import SQLiteMovementRepository
client = TestClient(app)
assert client.get('/api/v1/openapi.json').status_code == 401
assert client.get('/api/v1/redoc').status_code == 404
for path in ['/', '/api/accounts', '/api/agent-tokens', '/api/assistant', '/openapi.json', '/assets/x']:
    assert client.get(path).status_code == 404, path
assert 'app.main' not in sys.modules
assert 'infrastructure.ai.vertex_gemini' not in sys.modules
repository = SQLiteMovementRepository(os.environ['BORJA_ACCOUNTS_DB'])
repository.create_account(Account('cash', 'Synthetic cash', AccountKind.CASH))
repository.create_account(Account('investment', 'Synthetic investment', AccountKind.INVESTMENT))
token = AgentTokenRepository(repository).issue('Synthetic full', {'cash': sorted(PERMISSIONS), 'investment': sorted(PERMISSIONS)}, datetime.now(timezone.utc) + timedelta(days=1))
schema = client.get('/api/v1/openapi.json', headers={'Authorization': 'Bearer ' + token['secret']}).json()
assert schema['components']['securitySchemes']['AgentBearer']['scheme'] == 'bearer'
assert all('/agent-tokens' not in path and '/assistant' not in path for path in schema['paths'])
catalog = schema['paths']['/accounts/{account_id}/concepts']['get']
assert catalog['operationId'] == 'listMovementConcepts'
assert catalog['security'] == [{'AgentBearer': []}]
assert len({operation['operationId'] for path in schema['paths'].values() for operation in path.values()}) == 32
"""
    result = subprocess.run([sys.executable, "-c", code], env={**os.environ, "BORJA_ACCOUNTS_DB": str(tmp_path / "server.db")},
                            capture_output=True, text=True)
    assert result.returncode == 0, result.stderr
