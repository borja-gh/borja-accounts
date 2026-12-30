import json
import re
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import app.agent_api as agent_api_module
from app.agent_api import ErrorResponse, create_agent_api
from domain.entities import Account
from domain.value_objects import AccountKind
from infrastructure.persistence.sqlite.agent_tokens import AgentTokenRepository, PERMISSIONS
from infrastructure.persistence.sqlite.repository import SQLiteMovementRepository

IF_MATCH_OPERATIONS = {
    "updateMovement", "deleteMovement", "updateBudget", "deleteBudget",
    "updateTransfer", "deleteTransfer", "updateHolding", "closeHolding",
}
IDEMPOTENT_OPERATIONS = {
    "createMovement", "createBudget", "createTransfer", "createHolding",
    "closePortfolio", "closePosition", "renamePortfolio",
}
EXPECTED_GRANTS = {
    "listGrantedAccounts": None,
    "listMovements": "movements:read",
    "createMovement": "movements:create",
    "getMovement": "movements:read",
    "updateMovement": "movements:update",
    "deleteMovement": "movements:delete",
    "listMovementConcepts": "movements:read",
    "getAccountBalance": "balances:read",
    "getNetExpenses": "expenses:read",
    "listBudgets": "budgets:read",
    "createBudget": "budgets:write",
    "getBudgetStatus": "budgets:read",
    "getBudget": "budgets:read",
    "updateBudget": "budgets:write",
    "deleteBudget": "budgets:delete",
    "listTransfers": "transfers:read",
    "createTransfer": "transfers:write",
    "updateTransfer": "transfers:write",
    "deleteTransfer": "transfers:delete",
    "listHoldings": "holdings:read",
    "createHolding": "holdings:write",
    "listClosedHoldings": "holdings:read",
    "getPortfolioReport": "holdings:read",
    "getHolding": "holdings:read",
    "updateHolding": "holdings:write",
    "closeHolding": "holdings:write",
    "closePortfolio": "holdings:write",
    "closePosition": "holdings:write",
    "renamePortfolio": "holdings:write",
    "getAccountKpis": "kpis:read",
    "getConsolidatedKpis": "consolidated:read",
    "getMonthlyReport": "monthly:read",
}


@pytest.fixture(scope="module")
def schema(tmp_path_factory):
    repository = SQLiteMovementRepository(str(tmp_path_factory.mktemp("openapi") / "test.db"))
    repository.create_account(Account("cash", "Synthetic cash", AccountKind.CASH))
    repository.create_account(Account("investment", "Synthetic investment", AccountKind.INVESTMENT))
    token = AgentTokenRepository(repository).issue(
        "Synthetic full", {"cash": sorted(PERMISSIONS), "investment": sorted(PERMISSIONS)},
        datetime.now(timezone.utc) + timedelta(days=1))
    owner = FastAPI()
    owner.mount("/api/v1", create_agent_api(repository))
    response = TestClient(owner).get(
        "/api/v1/openapi.json", headers={"Authorization": "Bearer " + token["secret"]})
    assert response.status_code == 200
    assert response.headers["cache-control"] == "private, no-store"
    assert response.headers["vary"] == "Authorization"
    assert response.json()["info"]["version"] == "0.4.1"
    return response.json()


def operations(schema):
    return {
        operation["operationId"]: (method.upper(), path, operation)
        for path, methods in schema["paths"].items()
        for method, operation in methods.items()
    }


def resolve(schema, ref):
    return schema["components"]["schemas"][ref.rsplit("/", 1)[-1]]


def validate_example(schema, node, value, context):
    if "$ref" in node:
        node = resolve(schema, node["$ref"])
    if node.get("type") == "array":
        assert isinstance(value, list), context
        for index, item in enumerate(value):
            validate_example(schema, node["items"], item, f"{context}[{index}]")
        return
    model = getattr(agent_api_module, node.get("title", ""), None)
    if model is not None:
        model.model_validate(value)
        return
    if "anyOf" in node:
        for alternative in node["anyOf"]:
            try:
                validate_example(schema, alternative, value, context)
                return
            except Exception:
                continue
        pytest.fail(f"Example does not match anyOf: {context}")
    assert isinstance(value, dict), context


def test_openapi_has_32_operations_with_grants_and_security(schema):
    ops = operations(schema)
    assert len(ops) == 32
    assert set(ops) == set(EXPECTED_GRANTS)
    for name, (method, _path, operation) in ops.items():
        assert operation.get("security") == [{"AgentBearer": []}], name
        assert operation.get("summary"), name
        assert operation.get("description"), name
        grant = EXPECTED_GRANTS[name]
        if grant is None:
            assert "Sin permiso concreto" in operation["description"]
        else:
            assert grant in operation["description"], name
            if name in {"createTransfer", "updateTransfer", "deleteTransfer"}:
                assert "ambas" in operation["description"], name


def test_openapi_errors_are_operation_specific(schema):
    for name, (method, _path, operation) in operations(schema).items():
        codes = set(operation["responses"])
        assert "401" in codes, name
        assert ("403" in codes) == (name != "listGrantedAccounts"), name
        assert ("422" in codes) == (name != "listGrantedAccounts"), name
        assert ("412" in codes) == (name in IF_MATCH_OPERATIONS), name
        assert ("428" in codes) == (name in IF_MATCH_OPERATIONS), name
        if method == "GET":
            assert "409" not in codes and "412" not in codes and "428" not in codes, name
        for code, response in operation["responses"].items():
            if code in ("200", "201", "204"):
                continue
            assert response.get("content", {}).get("application/json", {}).get("schema") == {
                "$ref": "#/components/schemas/ErrorResponse"}, (name, code)
            example = response["content"]["application/json"]["example"]
            ErrorResponse.model_validate(example)
            assert example["error"]["code"], (name, code)
        # Each error example must carry a distinct, operation-relevant code.
        error_codes = {
            code: resp["content"]["application/json"]["example"]["error"]["code"]
            for code, resp in operation["responses"].items() if code not in ("200", "201", "204")
        }
        assert error_codes["401"] == "invalid_token"
        if "403" in error_codes:
            assert error_codes["403"] == "permission_denied"
        if "412" in error_codes:
            assert error_codes["412"] == "stale_version"
        if "428" in error_codes:
            assert error_codes["428"] == "version_required"


def test_openapi_204_has_no_body_and_successes_have_examples(schema):
    for name, (_method, _path, operation) in operations(schema).items():
        if "204" in operation["responses"]:
            assert "content" not in operation["responses"]["204"], name
            assert "schema" not in json.dumps(operation["responses"]["204"]), name
        for code, response in operation["responses"].items():
            if code in ("200", "201"):
                content = response["content"]["application/json"]
                schema_node = content["schema"]
                assert schema_node.get("$ref") or (
                    schema_node.get("type") == "array"
                    and schema_node.get("items", {}).get("$ref")), (name, code)
                assert "example" in content, (name, code)
        if "requestBody" in operation:
            content = operation["requestBody"]["content"]["application/json"]
            assert content["schema"].get("$ref"), name
            assert "example" in content, name


def test_openapi_examples_validate_against_models(schema):
    for name, (_method, _path, operation) in operations(schema).items():
        if "requestBody" in operation:
            content = operation["requestBody"]["content"]["application/json"]
            validate_example(schema, content["schema"], content["example"], f"{name} request")
        for code, response in operation["responses"].items():
            content = response.get("content", {}).get("application/json")
            if content and "example" in content:
                validate_example(schema, content["schema"], content["example"], f"{name} {code}")


def test_openapi_parameters_documented_with_examples(schema):
    for name, (_method, _path, operation) in operations(schema).items():
        for param in operation.get("parameters", []):
            assert param.get("description"), (name, param["name"])
            assert "example" in param["schema"], (name, param["name"])
        headers = {param["name"].lower(): param for param in operation.get("parameters", [])
                   if param["in"] == "header"}
        if name in IDEMPOTENT_OPERATIONS:
            assert headers["idempotency-key"]["required"] is True, name
            assert "409" in operation["responses"], name
        if name in IF_MATCH_OPERATIONS:
            assert "if-match" in headers, name
            assert "428" in operation["responses"] and "412" in operation["responses"], name


def test_openapi_covers_fx_limitations_and_receipts(schema):
    text = json.dumps(schema)
    assert "exchange_rate" in text and "explicit_fx_required" in text
    assert "No hay venta parcial" in text
    assert "transfers:delete" in text and "budgets:delete" in text
    assert "consolidated:read" in text
    # No operation may leak real-looking data: examples are synthetic.
    assert "Synthetic" in text
    for name, (_method, _path, operation) in operations(schema).items():
        if name in {"createMovement", "createTransfer", "createHolding", "createBudget"}:
            assert "Idempotency-Key" in operation["description"], name
