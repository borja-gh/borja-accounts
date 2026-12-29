import os
import runpy
import sys
import tempfile
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app.agent_api import create_agent_api
from application.use_cases.add_movement import AddMovementUseCase
from application.use_cases.create_account import CreateAccountUseCase
from application.use_cases.transfer_between_accounts import TransferBetweenAccountsUseCase
from domain.entities import Account
from domain.services.ledger import LedgerService
from domain.value_objects import AccountKind
from infrastructure.persistence.sqlite.agent_tokens import AgentTokenRepository
from infrastructure.persistence.sqlite.repository import SQLiteMovementRepository

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def repository():
    fd, db_path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    os.remove(db_path)
    yield SQLiteMovementRepository(db_path)
    os.remove(db_path)


@pytest.fixture
def ledger():
    return LedgerService()


def issue(repository, grants):
    token = AgentTokenRepository(repository).issue(
        "Synthetic agent", grants, datetime.now(timezone.utc) + timedelta(days=1))
    app = FastAPI()
    app.mount("/api/v1", create_agent_api(repository))
    client = TestClient(app, base_url="http://127.0.0.1:8001")
    client.headers["Authorization"] = "Bearer " + token["secret"]
    return client


def add(repository, ledger, account_id, tipo, concepto, total, fecha, subconcepto=None, currency=None):
    data = {"tipo": tipo, "concepto": concepto, "total": total, "fecha": fecha}
    if subconcepto is not None:
        data["subconcepto"] = subconcepto
    if currency is not None:
        data["currency"] = currency
    return AddMovementUseCase(repository, ledger).execute(account_id, data)


def seed_cash(repository, ledger):
    cash = CreateAccountUseCase(repository, ledger).execute(
        {"name": "Cash", "kind": "CASH", "currency": "EUR"})
    other = CreateAccountUseCase(repository, ledger).execute(
        {"name": "Other", "kind": "CASH", "currency": "EUR"})
    add(repository, ledger, cash.id, "Gasto", "Super", 100, "2025-01-03", subconcepto="Mercado")
    add(repository, ledger, cash.id, "Devolución", "Super", 30, "2025-01-04", subconcepto="Mercado")
    add(repository, ledger, cash.id, "Transferencia", "A cuenta secreta", 40, "2025-01-05", subconcepto="Oculto")
    TransferBetweenAccountsUseCase(repository, ledger, {cash.id, other.id}).execute(
        {"origen": cash.id, "destino": other.id, "total": 999, "fecha": "2025-01-06"})
    add(repository, ledger, cash.id, "Gasto", "Super", 20, "2025-02-03")
    return cash, other


def test_agent_expenses_incluyen_externa_agrupada_y_excluyen_enlazada(repository, ledger):
    cash, _ = seed_cash(repository, ledger)
    client = issue(repository, {cash.id: ["expenses:read"]})

    result = client.get(f"/api/v1/accounts/{cash.id}/expenses").json()

    assert result["total"] == 130
    assert result["concepts"] == [
        {"concept": "Super", "net_expense": 90},
        {"concept": "Transferencias externas", "net_expense": 40},
    ]
    assert "A cuenta secreta" not in str(result)
    assert "Oculto" not in str(result)


def test_agent_expenses_respetan_fechos_y_divisa(repository, ledger):
    cash, _ = seed_cash(repository, ledger)
    client = issue(repository, {cash.id: ["expenses:read"]})
    result = client.get(f"/api/v1/accounts/{cash.id}/expenses", params={
        "date_from": "2025-02-01T00:00:00", "date_to": "2025-02-28T23:59:59"}).json()
    assert (result["total"], result["concepts"]) == (20, [{"concept": "Super", "net_expense": 20}])

    mixed = CreateAccountUseCase(repository, ledger).execute(
        {"name": "Mixed", "kind": "CASH", "currency": "MIXED"})
    add(repository, ledger, mixed.id, "Gasto", "Super", 10, "2025-01-03", currency="EUR")
    add(repository, ledger, mixed.id, "Transferencia", "A externa", 25, "2025-01-04", currency="USD")
    add(repository, ledger, mixed.id, "Devolución", "Super", 5, "2025-01-05", currency="USD")
    add(repository, ledger, mixed.id, "Transferencia", "A externa", 7, "2025-01-06", currency="EUR")
    mixed_client = issue(repository, {mixed.id: ["expenses:read"]})
    assert mixed_client.get(f"/api/v1/accounts/{mixed.id}/expenses").status_code == 400
    usd = mixed_client.get(f"/api/v1/accounts/{mixed.id}/expenses", params={"currency": "USD"}).json()
    assert usd["total"] == 20
    assert usd["concepts"] == [
        {"concept": "Super", "net_expense": -5},
        {"concept": "Transferencias externas", "net_expense": 25},
    ]
    eur = mixed_client.get(f"/api/v1/accounts/{mixed.id}/expenses", params={"currency": "EUR"}).json()
    assert eur["total"] == 17


def test_agent_expenses_investment_no_trata_salida_sin_enlace_como_gasto(repository, ledger):
    investment = CreateAccountUseCase(repository, ledger).execute(
        {"name": "Inv", "kind": "INVESTMENT", "currency": "EUR"})
    add(repository, ledger, investment.id, "Gasto", "Comisión", 50, "2025-01-03")
    add(repository, ledger, investment.id, "Transferencia", "A externa", 999, "2025-01-04")
    client = issue(repository, {investment.id: ["expenses:read"]})

    result = client.get(f"/api/v1/accounts/{investment.id}/expenses").json()

    assert result["total"] == 50
    assert result["concepts"] == [{"concept": "Comisión", "net_expense": 50}]


def test_agent_expenses_exige_permiso_de_lectura_de_gastos(repository, ledger):
    cash, _ = seed_cash(repository, ledger)
    reader = issue(repository, {cash.id: ["movements:read"]})
    assert reader.get(f"/api/v1/accounts/{cash.id}/expenses").status_code == 403
    other_only = issue(repository, {"other": ["expenses:read"]})
    assert other_only.get(f"/api/v1/accounts/{cash.id}/expenses").status_code == 403


@pytest.fixture
def owner(tmp_path, monkeypatch):
    monkeypatch.setenv("BORJA_ACCOUNTS_DB", str(tmp_path / "accounts.db"))
    monkeypatch.setenv("BORJA_ACCOUNTS_REFERENCE_NOW", "2026-03-20T12:00:00+00:00")
    runtime = runpy.run_path(str(ROOT / "app/main.py"))
    with TestClient(runtime["app"]) as client:
        yield client


def local_add(client, account, tipo, concepto, total, fecha, subconcepto=None):
    response = client.post(f"/api/movimiento/{account}", json={
        "fecha": fecha, "tipo": tipo, "concepto": concepto, "subconcepto": subconcepto, "total": total})
    assert response.status_code == 200
    return response


def test_local_investment_no_cuenta_salida_sin_enlace_como_gasto(owner):
    client = owner
    account = client.post("/api/accounts", json={"name": "Inv", "kind": "INVESTMENT", "currency": "EUR"}).json()["id"]
    local_add(client, account, "Gasto", "Comisión", 20, "2026-02-03")
    local_add(client, account, "Gasto", "Comisión", 50, "2026-03-03")
    local_add(client, account, "Transferencia", "A externa", 999, "2026-03-04")

    alert = client.get(f"/api/accounts/{account}/gastos-mes-actual").json()
    assert (alert["alert"]["curTotal"], alert["alert"]["avg"]) == (50, 20)
    evolution = client.get(f"/api/accounts/{account}/gastos-evolucion?range=1m").json()
    assert evolution["gastos"] == [50]
    assert {entry["concepto"] for entry in evolution["conceptos"]} == {"Comisión"}
    ranking = client.get(f"/api/accounts/{account}/gastos-ranking?range=1m&mode=total").json()
    assert [(e["concepto"], e["valor"]) for e in ranking["ranking"]["entries"]] == [("Comisión", 50)]
    mensual = client.get(f"/api/accounts/{account}/mensual-evolucion?range=1m").json()
    assert (mensual["gastos"], mensual["balance"]) == ([50], [-50])


def test_local_cash_si_cuenta_salida_externa_con_devolucion_parcial(owner):
    client = owner
    account = client.post("/api/accounts", json={"name": "Cash", "kind": "CASH", "currency": "EUR"}).json()["id"]
    local_add(client, account, "Gasto", "Super", 20, "2026-02-03")
    local_add(client, account, "Gasto", "Super", 50, "2026-03-03")
    local_add(client, account, "Transferencia", "A externa", 999, "2026-03-04")
    local_add(client, account, "Devolución", "A externa", 20, "2026-03-05")

    alert = client.get(f"/api/accounts/{account}/gastos-mes-actual").json()
    assert alert["alert"]["curTotal"] == 1029
    evolution = client.get(f"/api/accounts/{account}/gastos-evolucion?range=1m").json()
    assert evolution["gastos"] == [1029]
    ranking = client.get(f"/api/accounts/{account}/gastos-ranking?range=1m&mode=total").json()
    assert {(e["concepto"], e["valor"]) for e in ranking["ranking"]["entries"]} == {
        ("Super", 50), ("A externa", 979)}
