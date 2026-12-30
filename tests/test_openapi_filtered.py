import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.agent_api import create_agent_api
from domain.entities import Account
from domain.value_objects import AccountKind
from infrastructure.persistence.sqlite.agent_tokens import AgentTokenRepository, PERMISSIONS
from infrastructure.persistence.sqlite.repository import SQLiteMovementRepository


@pytest.fixture
def api(tmp_path):
    repository = SQLiteMovementRepository(str(tmp_path / "filtered.db"))
    repository.create_account(Account("cash", "Synthetic cash", AccountKind.CASH))
    repository.create_account(Account("other", "Synthetic other", AccountKind.CASH))
    repository.create_account(Account("mixed", "Synthetic mixed", AccountKind.CASH, "MIXED"))
    repository.create_account(Account("investment", "Synthetic investment", AccountKind.INVESTMENT))
    owner = FastAPI()
    owner.mount("/api/v1", create_agent_api(repository))
    return TestClient(owner, base_url="http://127.0.0.1:8001"), repository


def issue(repository, grants):
    return AgentTokenRepository(repository).issue(
        "Synthetic filtered", grants, datetime.now(timezone.utc) + timedelta(days=1))


def fetch(client, secret=None):
    headers = {"Authorization": "Bearer " + secret} if secret else {}
    return client.get("/api/v1/openapi.json", headers=headers)


def operation_ids(schema):
    return {op["operationId"] for methods in schema["paths"].values() for op in methods.values()}


def assert_refs_resolve(schema):
    schemas = schema["components"]["schemas"]
    stack = [schema]
    while stack:
        node = stack.pop()
        if isinstance(node, dict):
            ref = node.get("$ref")
            if isinstance(ref, str) and ref.startswith("#/components/schemas/"):
                assert ref.rsplit("/", 1)[-1] in schemas, ref
            stack.extend(node.values())
        elif isinstance(node, list):
            stack.extend(node)


def test_openapi_requires_bearer_and_returns_no_schema(api):
    client, repository = api
    for headers in ({}, {"Authorization": "Bearer invalid"}, {"Authorization": "Token abc"}):
        response = client.get("/api/v1/openapi.json", headers=headers)
        assert response.status_code == 401
        assert response.headers["www-authenticate"] == "Bearer"
        assert "paths" not in response.json()
        assert response.headers["cache-control"] == "private, no-store"
        assert response.headers["vary"] == "Authorization"
    token = issue(repository, {"cash": ["movements:read"]})
    with repository._connect() as conn:
        conn.execute("UPDATE agent_tokens SET expires_at = ? WHERE id = ?",
                     ((datetime.now(timezone.utc) - timedelta(days=1)).isoformat(), token["id"]))
    assert fetch(client, token["secret"]).status_code == 401


def test_revoked_token_gets_401_on_openapi(api):
    client, repository = api
    token = issue(repository, {"cash": ["movements:read"]})
    assert fetch(client, token["secret"]).status_code == 200
    AgentTokenRepository(repository).revoke(token["id"])
    assert fetch(client, token["secret"]).status_code == 401


def test_filtered_schema_follows_permission_and_account(api):
    client, repository = api
    token = issue(repository, {"cash": ["movements:read", "balances:read"]})
    response = fetch(client, token["secret"])
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["vary"] == "Authorization"
    schema = response.json()
    assert operation_ids(schema) == {
        "listGrantedAccounts", "listMovements", "getMovement", "listMovementConcepts", "getAccountBalance"}
    assert set(schema["components"]["schemas"]) == {
        "AccountResponse", "BalanceResponse", "ErrorDetail", "ErrorResponse",
        "MovementConcept", "MovementConceptsByType", "MovementPage", "MovementResponse"}
    assert "BudgetCreate" not in str(schema) and "HoldingCreate" not in str(schema)
    assert_refs_resolve(schema)


def test_filtered_schema_respects_account_kind(api):
    client, repository = api
    token = issue(repository, {"investment": ["budgets:read", "monthly:read", "holdings:read"]})
    ids = operation_ids(fetch(client, token["secret"]).json())
    assert not any(name in ids for name in (
        "listBudgets", "getBudget", "getBudgetStatus", "getMonthlyReport"))
    assert {"listHoldings", "listClosedHoldings", "getHolding", "getPortfolioReport"} <= ids
    token = issue(repository, {"cash": ["holdings:read", "holdings:write", "budgets:read"]})
    ids = operation_ids(fetch(client, token["secret"]).json())
    assert not any(name in ids for name in ("listHoldings", "createHolding", "listClosedHoldings"))
    assert ids == {"listGrantedAccounts", "listBudgets", "getBudget", "getBudgetStatus"}


def test_transfers_require_permission_in_both_accounts(api):
    client, repository = api
    token = issue(repository, {"cash": ["transfers:write", "transfers:delete", "transfers:read"]})
    ids = operation_ids(fetch(client, token["secret"]).json())
    assert "listTransfers" in ids
    assert not any(name in ids for name in ("createTransfer", "updateTransfer", "deleteTransfer"))
    token = issue(repository, {"cash": ["transfers:write"], "other": ["transfers:write"]})
    ids = operation_ids(fetch(client, token["secret"]).json())
    assert {"createTransfer", "updateTransfer"} <= ids and "deleteTransfer" not in ids
    token = issue(repository, {"mixed": ["transfers:write"]})
    assert "createTransfer" in operation_ids(fetch(client, token["secret"]).json())


def test_balances_only_profile_restricts_account_response(api):
    client, repository = api
    token = issue(repository, {"cash": ["balances:read"]})
    schema = fetch(client, token["secret"]).json()
    assert operation_ids(schema) == {"listGrantedAccounts", "getAccountBalance"}
    items = schema["components"]["schemas"]["AccountResponse"]["properties"]["permissions"]["items"]
    assert items["enum"] == ["balances:read"]
    example = schema["paths"]["/accounts"]["get"]["responses"]["200"]["content"]["application/json"]["example"]
    assert example == [{"id": "synthetic-cash", "name": "Synthetic cash", "kind": "CASH",
                        "currency": "EUR", "permissions": ["balances:read"]}]
    assert "escritura" not in schema["info"]["description"].lower()
    assert_refs_resolve(schema)


def test_token_without_grants_only_lists_accounts(api):
    client, repository = api
    token = AgentTokenRepository(repository).issue(
        "Synthetic empty", {}, datetime.now(timezone.utc) + timedelta(days=1))
    schema = fetch(client, token["secret"]).json()
    assert operation_ids(schema) == {"listGrantedAccounts"}
    items = schema["components"]["schemas"]["AccountResponse"]["properties"]["permissions"]["items"]
    assert "enum" not in items
    example = schema["paths"]["/accounts"]["get"]["responses"]["200"]["content"]["application/json"]["example"]
    assert example == []
    assert "escritura" not in schema["info"]["description"].lower()
    assert_refs_resolve(schema)


def test_consecutive_profiles_do_not_share_schemas(api):
    client, repository = api
    narrow = issue(repository, {"cash": ["movements:read"]})
    full = issue(repository, {"cash": sorted(PERMISSIONS), "investment": sorted(PERMISSIONS)})
    first = fetch(client, narrow["secret"]).json()
    assert len(operation_ids(fetch(client, full["secret"]).json())) == 32
    assert fetch(client, narrow["secret"]).json() == first
    assert operation_ids(first) == {
        "listGrantedAccounts", "listMovements", "getMovement", "listMovementConcepts"}


def test_full_grants_cover_all_32_operations(api):
    client, repository = api
    token = issue(repository, {"cash": sorted(PERMISSIONS), "investment": sorted(PERMISSIONS)})
    schema = fetch(client, token["secret"]).json()
    assert schema["info"]["version"] == "0.4.1"
    assert len(operation_ids(schema)) == 32
    items = schema["components"]["schemas"]["AccountResponse"]["properties"]["permissions"]["items"]
    assert items["enum"] == sorted(PERMISSIONS)
    example = schema["paths"]["/accounts"]["get"]["responses"]["200"]["content"]["application/json"]["example"]
    assert example[0]["permissions"] == sorted(PERMISSIONS)
    assert_refs_resolve(schema)


def test_docs_shell_is_local_and_openapi_still_requires_auth(api):
    client, _repository = api
    response = client.get("/api/v1/docs")
    assert response.status_code == 200
    assert "cdn." not in response.text and "https://" not in response.text and "http://" not in response.text
    assert 'type="password"' in response.text and "openapi.json" in response.text
    assert "requestId" in response.text and "current !== requestId" in response.text
    assert client.get("/api/v1/redoc").status_code == 404
    assert client.get("/api/v1/openapi.json").status_code == 401


def test_standalone_listener_applies_same_filtered_openapi(tmp_path, monkeypatch):
    import importlib
    db_path = str(tmp_path / "standalone.db")
    monkeypatch.setenv("BORJA_ACCOUNTS_DB", db_path)
    repository = SQLiteMovementRepository(db_path)
    repository.create_account(Account("cash", "Synthetic cash", AccountKind.CASH))
    token = issue(repository, {"cash": ["expenses:read"]})
    module = importlib.import_module("app.agent_api_server")
    standalone = TestClient(module.create_app(db_path), base_url="http://127.0.0.1:8002")
    assert standalone.get("/api/v1/openapi.json").status_code == 401
    assert standalone.get("/openapi.json").status_code == 404
    schema = standalone.get("/api/v1/openapi.json",
                            headers={"Authorization": "Bearer " + token["secret"]}).json()
    assert operation_ids(schema) == {"listGrantedAccounts", "getNetExpenses"}
    assert_refs_resolve(schema)
