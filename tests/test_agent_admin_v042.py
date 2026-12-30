import hashlib
import sqlite3
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sys

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from app.agent_admin import create_agent_admin_router
from app.agent_api import create_agent_api
from domain.entities import Account
from domain.value_objects import AccountKind
from infrastructure.persistence.sqlite.agent_tokens import AgentTokenRepository
from infrastructure.persistence.sqlite.repository import SQLiteMovementRepository

FUTURE = datetime.now(timezone.utc) + timedelta(days=30)


@pytest.fixture
def owner(tmp_path):
    db = tmp_path / "test.db"
    repository = SQLiteMovementRepository(str(db))
    repository.create_account(Account("cash", "Synthetic cash", AccountKind.CASH))
    repository.create_account(Account("other", "Synthetic other", AccountKind.CASH))
    app = FastAPI()
    app.include_router(create_agent_admin_router(repository))
    app.mount("/api/v1", create_agent_api(repository))
    return TestClient(app, base_url="http://127.0.0.1:8001"), repository, db


def issue(client, grants=None, name="Synthetic agent"):
    response = client.post("/api/agent-tokens", json={
        "name": name, "grants": grants or {"cash": ["movements:read"]}, "expires_at": FUTURE.isoformat(),
    })
    assert response.status_code == 201, response.text
    return response.json()


def as_agent(client, secret):
    client.headers["Authorization"] = "Bearer " + secret
    return client


def expire_token(db, token_id):
    with sqlite3.connect(db) as conn:
        conn.execute("UPDATE agent_tokens SET expires_at = ? WHERE id = ?",
                     ((datetime.now(timezone.utc) - timedelta(days=1)).isoformat(), token_id))


def test_update_grants_applies_immediately_and_atomically(owner):
    client, repository, _ = owner
    token = issue(client)
    agent = as_agent(client, token["secret"])
    assert agent.get("/api/v1/accounts/cash/movements").status_code == 200
    assert agent.post("/api/v1/accounts/cash/movements", headers={"Idempotency-Key": "k1"}, json={
        "type": "Gasto", "concept": "Synthetic", "amount": 10, "occurred_at": "2025-01-03T12:00:00",
    }).status_code == 403

    updated = client.put(f"/api/agent-tokens/{token['id']}", json={
        "grants": {"cash": ["movements:read", "movements:create"], "other": ["balances:read"]},
    })
    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert "secret" not in body and "secret_hash" not in body
    assert body["id"] == token["id"] and body["name"] == token["name"]
    assert body["expires_at"] == token["expires_at"] and body["created_at"] == token["created_at"]
    assert {k: sorted(v) for k, v in body["grants"].items()} == {"cash": ["movements:create", "movements:read"], "other": ["balances:read"]}

    accounts = agent.get("/api/v1/accounts").json()
    assert [a["id"] for a in accounts] == ["cash", "other"]
    assert set(accounts[0]["permissions"]) == {"movements:read", "movements:create"}
    assert agent.post("/api/v1/accounts/cash/movements", headers={"Idempotency-Key": "k1"}, json={
        "type": "Gasto", "concept": "Synthetic", "amount": 10, "occurred_at": "2025-01-03T12:00:00",
    }).status_code == 201

    # Removing a permission revokes access with the same Bearer.
    removed = client.put(f"/api/agent-tokens/{token['id']}", json={"grants": {"cash": ["movements:read"]}})
    assert removed.status_code == 200
    assert agent.post("/api/v1/accounts/cash/movements", headers={"Idempotency-Key": "k2"}, json={
        "type": "Gasto", "concept": "Synthetic", "amount": 10, "occurred_at": "2025-01-03T12:00:00",
    }).status_code == 403
    assert agent.get("/api/v1/accounts/cash/balance").status_code == 403

    # Invalid edits leave the previous grants untouched.
    for payload, status in [
        ({"grants": {"cash": []}}, 422),
        ({"grants": {}}, 422),
        ({"grants": {"cash": ["*"]}}, 422),
        ({"grants": {"missing": ["movements:read"]}}, 404),
        ({"grants": {"cash": ["movements:read"]}, "expires_at": FUTURE.isoformat()}, 422),
    ]:
        assert client.put(f"/api/agent-tokens/{token['id']}", json=payload).status_code == status, payload
    listed = client.get("/api/agent-tokens").json()["tokens"][0]
    assert listed["grants"] == {"cash": ["movements:read"]}

    assert client.put("/api/agent-tokens/no-such-id", json={"grants": {"cash": ["movements:read"]}}).status_code in {404, 422}


def test_update_grants_rejects_revoked_and_expired(owner):
    client, _, db = owner
    revoked = issue(client, name="Revoked")
    assert client.post(f"/api/agent-tokens/{revoked['id']}/revoke").status_code == 204
    assert client.put(f"/api/agent-tokens/{revoked['id']}", json={"grants": {"cash": ["balances:read"]}}).status_code == 409

    expired = issue(client, name="Expired")
    expire_token(db, expired["id"])
    assert client.put(f"/api/agent-tokens/{expired['id']}", json={"grants": {"cash": ["balances:read"]}}).status_code == 409
    assert client.post(f"/api/agent-tokens/{expired['id']}/rotate").status_code == 409


def test_rotate_invalidates_old_secret_and_preserves_metadata(owner):
    client, repository, db = owner
    token = issue(client, grants={"cash": ["movements:read", "balances:read"]})
    rotated = client.post(f"/api/agent-tokens/{token['id']}/rotate")
    assert rotated.status_code == 200, rotated.text
    body = rotated.json()
    assert body["secret"].startswith("ba_") and body["secret"] != token["secret"]
    assert body["id"] == token["id"] and body["name"] == token["name"]
    assert body["created_at"] == token["created_at"] and body["expires_at"] == token["expires_at"]
    assert body["revoked_at"] is None
    assert {k: sorted(v) for k, v in body["grants"].items()} == {k: sorted(v) for k, v in token["grants"].items()}
    assert "secret_hash" not in body and "secret_hash" not in client.get("/api/agent-tokens").text
    assert token["secret"] not in rotated.text.replace(body["secret"], "")

    with sqlite3.connect(db) as conn:
        row = conn.execute("SELECT secret_hash FROM agent_tokens WHERE id = ?", (token["id"],)).fetchone()
    assert row[0] == hashlib.sha256(body["secret"].encode()).hexdigest()
    assert row[0] != hashlib.sha256(token["secret"].encode()).hexdigest()

    assert as_agent(client, token["secret"]).get("/api/v1/accounts/cash/movements").status_code == 401
    assert as_agent(client, body["secret"]).get("/api/v1/accounts/cash/movements").status_code == 200

    revoked = issue(client, name="Revoked")
    client.post(f"/api/agent-tokens/{revoked['id']}/revoke")
    assert client.post(f"/api/agent-tokens/{revoked['id']}/rotate").status_code == 409
    assert client.post("/api/agent-tokens/no-such-id/rotate").status_code in {404, 422}


def test_admin_routes_stay_local_and_out_of_agent_api(owner):
    client, repository, _ = owner
    token = issue(client)
    cross = {"Origin": "http://example.com", "Sec-Fetch-Site": "cross-site"}
    assert client.put(f"/api/agent-tokens/{token['id']}", json={"grants": {"cash": ["balances:read"]}}, headers=cross).status_code == 403
    assert client.post(f"/api/agent-tokens/{token['id']}/rotate", headers=cross).status_code == 403
    assert client.get("/api/agent-tokens").status_code == 200
    assert client.get("/api/agent-tokens").json()["tokens"][0]["grants"] == {"cash": ["movements:read"]}

    remote = TestClient(owner[0].app, base_url="http://example.com")
    assert remote.put(f"/api/agent-tokens/{token['id']}", json={"grants": {"cash": ["balances:read"]}}).status_code == 403

    agent = as_agent(client, token["secret"])
    schema = agent.get("/api/v1/openapi.json").json()
    assert schema["info"]["version"] == "0.4.2"
    assert all("/agent-tokens" not in path for path in schema["paths"])
    assert agent.get("/api/v1/agent-tokens").status_code in {404, 405}


def test_filtered_openapi_reflects_grant_changes(owner):
    client, _, _ = owner
    token = issue(client, grants={"cash": ["movements:read"]})
    agent = as_agent(client, token["secret"])
    before = agent.get("/api/v1/openapi.json").json()["paths"]
    assert "/accounts/{account_id}/movements" in before
    assert "/accounts/{account_id}/balance" not in before
    client.put(f"/api/agent-tokens/{token['id']}", json={"grants": {"cash": ["balances:read"]}})
    after = agent.get("/api/v1/openapi.json").json()["paths"]
    assert "/accounts/{account_id}/balance" in after
    assert "/accounts/{account_id}/movements" not in after
