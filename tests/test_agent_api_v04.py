import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.agent_admin import create_agent_admin_router
from app.agent_api import create_agent_api
from domain.entities import Account, Movement
from domain.value_objects import AccountKind
from infrastructure.persistence.sqlite.agent_tokens import AgentTokenRepository
from infrastructure.persistence.sqlite.repository import SQLiteMovementRepository

OLD_PERMISSIONS = ["movements:read", "movements:create", "movements:update", "balances:read", "expenses:read"]
REFERENCE = "2025-01-15T12:00:00+00:00"


@pytest.fixture
def api(tmp_path):
    repository = SQLiteMovementRepository(str(tmp_path / "test.db"))
    repository.create_account(Account("cash", "Synthetic cash", AccountKind.CASH))
    repository.create_account(Account("other", "Synthetic other", AccountKind.CASH))
    repository.create_account(Account("usd", "Synthetic USD", AccountKind.CASH, "USD"))
    repository.create_account(Account("investment", "Synthetic investment", AccountKind.INVESTMENT),
                              Movement("investment", datetime(2025, 1, 1), "Saldo Inicial", "Opening", 1000, 1000))
    owner = FastAPI()
    owner.include_router(create_agent_admin_router(repository))
    owner.mount("/api/v1", create_agent_api(repository))
    client = TestClient(owner, base_url="http://127.0.0.1:8001")
    return client, repository


def issue(client, repository, grants):
    token = AgentTokenRepository(repository).issue(
        "Synthetic v04", grants, datetime.now(timezone.utc) + timedelta(days=1))
    client.headers["Authorization"] = "Bearer " + token["secret"]
    return token


def full(client, repository, account="cash"):
    return issue(client, repository, {account: [
        "movements:read", "movements:create", "movements:update", "movements:delete",
        "balances:read", "expenses:read", "budgets:read", "budgets:write", "budgets:delete",
        "transfers:read", "transfers:write", "holdings:read", "holdings:write",
        "kpis:read", "consolidated:read", "monthly:read",
    ]})


def test_old_tokens_gain_no_new_permissions(api):
    client, repository = api
    issue(client, repository, {"cash": OLD_PERMISSIONS})
    assert client.get("/api/v1/accounts/cash/budgets").status_code == 403
    assert client.get("/api/v1/accounts/cash/transfers").status_code == 403
    assert client.get("/api/v1/accounts/cash/holdings").status_code == 403
    assert client.get("/api/v1/accounts/cash/kpis").status_code == 403
    assert client.get("/api/v1/accounts/cash/monthly/2025-01").status_code == 403
    assert client.get("/api/v1/consolidated/kpis", params={"currency": "EUR"}).status_code == 403


def test_budgets_crud_etag_and_idempotency(api):
    client, repository = api
    full(client, repository)
    client.post("/api/v1/accounts/cash/movements", headers={"Idempotency-Key": "m1"}, json={
        "type": "Gasto", "concept": "Synthetic", "amount": 10, "occurred_at": "2025-01-10T12:00:00"})
    body = {"period_type": "month", "year": 2025, "month": 1, "amount": 100}
    created = client.post("/api/v1/accounts/cash/budgets", headers={"Idempotency-Key": "b1"}, json=body)
    assert created.status_code == 201, created.text
    assert created.json()["version"] == created.headers["etag"].strip('"')
    assert client.post("/api/v1/accounts/cash/budgets", headers={"Idempotency-Key": "b1"}, json=body).json() == created.json()
    assert client.post("/api/v1/accounts/cash/budgets", headers={"Idempotency-Key": "b1"},
                       json={**body, "amount": 200}).status_code == 409
    path = f"/api/v1/accounts/cash/budgets/{created.json()['id']}"
    assert client.get(path).status_code == 200
    assert client.patch(path, json={"amount": 120}).status_code == 428
    assert client.patch(path, headers={"If-Match": created.headers["etag"]}, json={"amount": 120}).status_code == 200
    assert client.patch(path, headers={"If-Match": created.headers["etag"]}, json={"amount": 130}).status_code == 412
    status = client.get("/api/v1/accounts/cash/budgets/status",
                        params={"period_type": "month", "year": 2025, "month": 1, "reference": REFERENCE})
    assert (status.json()["budget"], status.json()["spent"]) == (120, 10)
    assert client.get("/api/v1/accounts/other/budgets").status_code == 403

    issue(client, repository, {"cash": ["budgets:read", "budgets:write"]})
    assert client.delete(path, headers={"If-Match": '"x"'}).status_code == 403
    issue(client, repository, {"cash": ["budgets:delete"]})
    assert client.delete(path).status_code == 428
    assert client.delete(path, headers={"If-Match": '"stale"'}).status_code == 412
    current = client.get("/api/v1/accounts/cash/budgets", )  # no read grant
    assert current.status_code == 403
    issue(client, repository, {"cash": ["budgets:read"]})
    etag = client.get(f"/api/v1/accounts/cash/budgets/{created.json()['id']}").headers["etag"]
    issue(client, repository, {"cash": ["budgets:delete"]})
    assert client.delete(path, headers={"If-Match": etag}).status_code == 204
    assert repository.list_cash_budgets("cash") == []


def test_delete_ordinary_movement_and_protected_ones(api):
    client, repository = api
    full(client, repository)
    created = client.post("/api/v1/accounts/cash/movements", headers={"Idempotency-Key": "d1"}, json={
        "type": "Gasto", "concept": "Synthetic", "amount": 10, "occurred_at": "2025-01-10T12:00:00"}).json()
    path = f"/api/v1/accounts/cash/movements/{created['id']}"
    assert client.delete(path).status_code == 428
    assert client.delete(path, headers={"If-Match": '"stale"'}).status_code == 412
    assert client.delete(path, headers={"If-Match": '"' + created["version"] + '"'}).status_code == 204
    assert repository.load("cash") == []

    repository.save("cash", [Movement("cash", datetime(2025, 1, 1), "Saldo Inicial", "Opening", 100, 100)])
    opening = client.get("/api/v1/accounts/cash/movements").json()["items"][0]
    assert client.delete(f"/api/v1/accounts/cash/movements/{opening['id']}",
                         headers={"If-Match": '"' + opening["version"] + '"'}).status_code == 409


def test_balance_at_date(api):
    client, repository = api
    full(client, repository)
    for key, amount, date in [("a", 50, "2025-01-05T10:00:00"), ("b", 20, "2025-01-20T10:00:00")]:
        client.post("/api/v1/accounts/cash/movements", headers={"Idempotency-Key": key}, json={
            "type": "Ingreso", "concept": "Synthetic", "amount": amount, "occurred_at": date})
    assert client.get("/api/v1/accounts/cash/balance", params={"at": "2025-01-10T00:00:00"}).json()["balance"] == 50
    assert client.get("/api/v1/accounts/cash/balance", params={"at": "2024-12-31T00:00:00"}).json()["balance"] == 0.0
    assert client.get("/api/v1/accounts/cash/balance").json()["balance"] == 70


def test_transfers_atomic_fx_and_permissions(api):
    client, repository = api
    full(client, repository, "cash")
    # transfers:write only on origin: destination grant is required.
    assert client.post("/api/v1/accounts/cash/transfers", headers={"Idempotency-Key": "t0"}, json={
        "destination_account_id": "other", "amount": 20, "occurred_at": "2025-01-04T10:00:00"}).status_code == 403
    issue(client, repository, {"cash": ["movements:read", "transfers:read", "transfers:write"],
                               "other": ["transfers:read", "transfers:write"]})
    created = client.post("/api/v1/accounts/cash/transfers", headers={"Idempotency-Key": "t1"}, json={
        "destination_account_id": "other", "amount": 20, "occurred_at": "2025-01-04T10:00:00",
        "subconcept": "Synthetic note"})
    assert created.status_code == 201, created.text
    assert {leg["account_id"] for leg in created.json()["legs"]} == {"cash", "other"}
    assert len(repository.load("cash")) == len(repository.load("other")) == 1
    assert client.post("/api/v1/accounts/cash/transfers", headers={"Idempotency-Key": "t1"}, json={
        "destination_account_id": "other", "amount": 20, "occurred_at": "2025-01-04T10:00:00",
        "subconcept": "Synthetic note"}).status_code == 201
    assert len(repository.load("cash")) == 1
    listing = client.get("/api/v1/accounts/cash/transfers").json()
    assert listing["items"] == [{"fecha": "2025-01-04 10:00:00", "dir": "out", "total": 20}]
    assert "OTHER" not in json.dumps(listing) and "Synthetic note" not in json.dumps(listing)

    leg = next(leg for leg in created.json()["legs"] if leg["account_id"] == "cash")
    path = f"/api/v1/accounts/cash/transfers/{leg['id']}"
    assert client.patch(path, json={"amount": 30}).status_code == 422
    assert client.patch(path, headers={"If-Match": '"' + leg["version"] + '"'},
                        json={"subconcept": "Changed"}).status_code == 200
    assert repository.load("other")[0].subconcept == "Changed"
    fresh = client.get(f"/api/v1/accounts/cash/movements/{leg['id']}").headers["etag"]
    assert client.delete(path, headers={"If-Match": fresh}).status_code == 204
    assert repository.load("cash") == [] and repository.load("other") == []

    # FX explícito obligatorio entre divisas distintas.
    assert client.post("/api/v1/accounts/cash/transfers", headers={"Idempotency-Key": "fx0"}, json={
        "destination_account_id": "usd", "amount": 20, "occurred_at": "2025-01-05T10:00:00"}).status_code == 403
    issue(client, repository, {"cash": ["transfers:write"], "usd": ["transfers:write"]})
    assert client.post("/api/v1/accounts/cash/transfers", headers={"Idempotency-Key": "fx1"}, json={
        "destination_account_id": "usd", "amount": 20, "occurred_at": "2025-01-05T10:00:00"}).status_code == 400
    assert client.post("/api/v1/accounts/cash/transfers", headers={"Idempotency-Key": "fx2"}, json={
        "destination_account_id": "usd", "amount": 20, "occurred_at": "2025-01-05T10:00:00",
        "exchange_rate": 1.1}).status_code == 201
    assert repository.load("usd")[0].amount == 22.0


def test_holdings_create_close_and_separate_commissions(api):
    client, repository = api
    full(client, repository, "investment")
    created = client.post("/api/v1/accounts/investment/holdings", headers={"Idempotency-Key": "h1"}, json={
        "portfolio": "Synthetic portfolio", "ticker": "SYN", "shares": 4, "price": 100,
        "buy_commission": 1.5, "occurred_at": "2025-01-02T10:00:00"})
    assert created.status_code == 201, created.text
    holding_id = created.json()["id"]
    open_rows = client.get("/api/v1/accounts/investment/holdings").json()
    assert (open_rows[0]["buy_commission"], open_rows[0]["sale_commission"], open_rows[0]["capital"]) == (1.5, 0, 401.5)
    assert client.get("/api/v1/accounts/investment/holdings/closed").json() == []
    etag = client.get(f"/api/v1/accounts/investment/holdings/{holding_id}").headers["etag"]
    assert client.post(f"/api/v1/accounts/investment/holdings/{holding_id}/close",
                       json={"close_price": 121.005, "sale_commission": 2.25, "occurred_at": "2025-01-04T10:00:00"}
                       ).status_code == 428
    closed = client.post(f"/api/v1/accounts/investment/holdings/{holding_id}/close",
                         headers={"If-Match": etag},
                         json={"close_price": 121.005, "sale_commission": 2.25, "occurred_at": "2025-01-04T10:00:00"})
    assert closed.status_code == 200, closed.text
    assert closed.json()["proceeds"] == 481.77
    closed_rows = client.get("/api/v1/accounts/investment/holdings/closed").json()
    assert (closed_rows[0]["buyCommission"], closed_rows[0]["saleCommission"], closed_rows[0]["pnl"]) == (1.5, 2.25, 80.27)
    assert client.get("/api/v1/accounts/investment/holdings").json() == []


def test_portfolio_close_vs_position_close_and_rename(api):
    client, repository = api
    full(client, repository, "investment")
    def buy(key, ticker, shares, date):
        return client.post("/api/v1/accounts/investment/holdings", headers={"Idempotency-Key": key}, json={
            "portfolio": "Synthetic portfolio", "ticker": ticker, "shares": shares, "price": 10,
            "occurred_at": date}).json()["id"]
    buy("p1", "AAA", 2, "2025-01-02T10:00:00")
    buy("p2", "AAA", 3, "2025-01-03T10:00:00")
    buy("p3", "BBB", 1, "2025-01-02T10:00:00")
    # Close only the AAA position: BBB must stay open.
    result = client.post("/api/v1/accounts/investment/portfolio/close-position",
                         headers={"Idempotency-Key": "cp1"}, json={
                             "portfolio": "Synthetic portfolio", "ticker": "AAA", "close_price": 12,
                             "occurred_at": "2025-01-10T10:00:00"})
    assert result.status_code == 200 and result.json()["closed"] == 2
    assert [h["ticker"] for h in client.get("/api/v1/accounts/investment/holdings").json()] == ["BBB"]
    # Close the whole portfolio: only BBB remains.
    bbb = client.get("/api/v1/accounts/investment/holdings").json()[0]
    result = client.post("/api/v1/accounts/investment/portfolio/close", headers={"Idempotency-Key": "cp2"}, json={
        "portfolio": "Synthetic portfolio", "prices": [{"holding_id": bbb["id"], "close_price": 11}],
        "occurred_at": "2025-01-11T10:00:00"})
    assert result.status_code == 200 and result.json()["closed"] == 1
    assert client.get("/api/v1/accounts/investment/holdings").json() == []
    assert client.post("/api/v1/accounts/investment/portfolio/rename", headers={"Idempotency-Key": "rn1"},
                       json={"portfolio": "Synthetic portfolio", "new_name": "Renamed portfolio"}).status_code == 200
    assert client.get("/api/v1/accounts/investment/portfolio").json()["totalCarteras"] >= 1


def test_kpis_and_consolidated_require_explicit_fx_and_grants(api):
    client, repository = api
    full(client, repository, "cash")
    client.post("/api/v1/accounts/cash/movements", headers={"Idempotency-Key": "k1"}, json={
        "type": "Gasto", "concept": "Synthetic", "amount": 10, "occurred_at": "2025-01-10T12:00:00"})
    kpis = client.get("/api/v1/accounts/cash/kpis", params={"reference": REFERENCE})
    assert kpis.status_code == 200 and kpis.json()["gastos"] == 10

    issue(client, repository, {"cash": ["consolidated:read"], "usd": ["consolidated:read"]})
    assert client.get("/api/v1/consolidated/kpis", params={"currency": "EUR"}).status_code == 422
    ok = client.get("/api/v1/consolidated/kpis",
                    params={"currency": "EUR", "fx_rates": json.dumps({"USD": 1.08}), "reference": REFERENCE})
    assert ok.status_code == 200 and {row["account_id"] for row in ok.json()["desglose"]} == {"cash", "usd"}
    issue(client, repository, {"cash": ["consolidated:read"]})
    only_cash = client.get("/api/v1/consolidated/kpis", params={"currency": "EUR", "reference": REFERENCE})
    assert only_cash.status_code == 200 and [row["account_id"] for row in only_cash.json()["desglose"]] == ["cash"]


def test_monthly_report_masks_counterparty(api):
    client, repository = api
    full(client, repository, "cash")
    client.post("/api/v1/accounts/cash/movements", headers={"Idempotency-Key": "mo1"}, json={
        "type": "Gasto", "concept": "Synthetic market", "subconcept": "Market", "amount": 10,
        "occurred_at": "2025-01-10T12:00:00"})
    issue(client, repository, {"cash": ["transfers:write"], "other": ["transfers:write"]})
    client.post("/api/v1/accounts/cash/transfers", headers={"Idempotency-Key": "mo2"}, json={
        "destination_account_id": "other", "amount": 20, "occurred_at": "2025-01-04T10:00:00",
        "subconcept": "Hidden note"})
    issue(client, repository, {"cash": ["monthly:read"]})
    response = client.get("/api/v1/accounts/cash/monthly/2025-01")
    assert response.status_code == 200, response.text
    assert response.json()["sections"][0]["currency"] == "EUR"
    assert "A OTHER" not in response.text and "Hidden note" not in response.text and "transfer_link" not in response.text
    assert response.status_code == 200
    assert client.get("/api/v1/accounts/investment/monthly/2025-01").status_code == 403
    assert client.get("/api/v1/accounts/cash/monthly/2025-13").status_code == 422


def test_openapi_contract_covers_v04(api):
    client, repository = api
    schema = client.get("/api/v1/openapi.json").json()
    operations = [op for methods in schema["paths"].values() for op in methods.values()]
    assert len(operations) == 32
    assert len({op["operationId"] for op in operations}) == 32
    assert all(op.get("security") == [{"AgentBearer": []}] for op in operations)
    assert all("/agent-tokens" not in path for path in schema["paths"])
    assert schema["components"]["securitySchemes"]["AgentBearer"]["scheme"] == "bearer"
    assert "movements:delete" in json.dumps(schema) and "consolidated:read" in json.dumps(schema)


def test_legacy_agent_tables_migrate_to_v04_permissions(tmp_path):
    path = str(tmp_path / "legacy.db")
    with sqlite3.connect(path) as conn:
        conn.executescript("""
            CREATE TABLE accounts (id TEXT PRIMARY KEY, name TEXT, kind TEXT, currency TEXT);
            CREATE TABLE movements (id TEXT PRIMARY KEY, account_id TEXT, occurred_at TEXT,
                                    type TEXT, concept TEXT, amount REAL, balance REAL);
            INSERT INTO accounts VALUES ('legacy', 'Synthetic legacy', 'CASH', 'EUR');
            CREATE TABLE agent_tokens (id TEXT PRIMARY KEY, name TEXT, secret_hash TEXT,
                                       created_at TEXT, expires_at TEXT, revoked_at TEXT);
            CREATE TABLE agent_grants (token_id TEXT, account_id TEXT, permission TEXT CHECK (permission IN (
                'movements:read', 'movements:create', 'movements:update', 'balances:read', 'expenses:read')),
                PRIMARY KEY (token_id, account_id, permission));
            CREATE TABLE agent_audit (id INTEGER PRIMARY KEY, token_id TEXT, account_id TEXT,
                                      movement_id TEXT, operation TEXT CHECK (operation IN ('create', 'update')),
                                      occurred_at TEXT, changed_fields_json TEXT);
            INSERT INTO agent_audit (token_id, account_id, movement_id, operation, occurred_at, changed_fields_json)
                VALUES ('t0', 'legacy', 'm0', 'create', '2025-01-01T00:00:00+00:00', '[]');
        """)
    repository = SQLiteMovementRepository(path)
    with repository._connect() as conn:
        assert conn.execute("SELECT resource_type, resource_id FROM agent_audit").fetchone() == ("movement", "m0")
    token = AgentTokenRepository(repository).issue(
        "Synthetic migrated", {"legacy": ["budgets:read", "consolidated:read"]},
        datetime.now(timezone.utc) + timedelta(days=1))
    assert token["grants"] == {"legacy": ["budgets:read", "consolidated:read"]}
