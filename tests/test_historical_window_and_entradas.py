import os
import runpy
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from application.use_cases.create_account import CreateAccountUseCase
from application.use_cases.get_consolidated_kpis import GetConsolidatedKPIsUseCase
from domain.entities import Account, Movement
from domain.services.ledger import LedgerService
from domain.services.kpi import compute_kpis
from domain.value_objects import AccountKind
from infrastructure.persistence.sqlite.repository import SQLiteMovementRepository

ROOT = Path(__file__).resolve().parents[1]
NOW = datetime(2026, 7, 15, 12, tzinfo=timezone.utc)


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


class FakeMarket:
    def __init__(self, rates):
        self.rates = rates

    def get_fx_rate(self, base, quote):
        return self.rates.get((base, quote))


def seed(repository, account_id, rows, kind=AccountKind.CASH, currency="EUR"):
    account = Account(id=account_id, name=account_id, kind=kind, currency=currency)
    repository.create_account(account)
    repository.save(account_id, [
        Movement(account_id=account_id, occurred_at=datetime.fromisoformat(date), type=movement_type,
                 concept="Test", amount=amount)
        for date, movement_type, amount in rows
    ])


def test_first_day_is_complete_and_partial_first_month_is_excluded(repository):
    seed(repository, "on-first", [("2026-01-01", "Ingreso", 100), ("2026-03-01", "Gasto", 10)])
    kpi = GetConsolidatedKPIsUseCase(repository, FakeMarket({})).execute("EUR", "mes", NOW)
    assert (kpi.historical_average.periods, kpi.historical_average.from_ym,
            kpi.historical_average.to_ym) == (6, "2026-01", "2026-06")
    assert kpi.historical_average.ingresos == round(100 / 6, 2)

    seed(repository, "late-first", [("2026-02-15", "Ingreso", 200), ("2026-03-01", "Gasto", 10)])
    other = GetConsolidatedKPIsUseCase(repository, FakeMarket({})).execute("EUR", "mes", NOW)
    # El primer movimiento global sigue siendo 2026-01-01: la ventana no cambia.
    assert (other.historical_average.periods, other.historical_average.from_ym) == (6, "2026-01")

    only_late = SQLiteMovementRepository(repository.db_path)
    only_late.delete_account("on-first")
    kpi = GetConsolidatedKPIsUseCase(only_late, FakeMarket({})).execute("EUR", "mes", NOW)
    assert (kpi.historical_average.periods, kpi.historical_average.from_ym,
            kpi.historical_average.to_ym) == (4, "2026-03", "2026-06")
    assert (kpi.historical_average.ingresos, kpi.historical_average.gastos) == (0, 2.5)


def test_quarter_block_incomplete_first_quarter_is_excluded(repository):
    seed(repository, "cash", [
        ("2025-11-15", "Ingreso", 999), ("2026-02-01", "Ingreso", 100),
        ("2026-05-01", "Ingreso", 50), ("2026-07-01", "Ingreso", 10),
    ])
    kpi = GetConsolidatedKPIsUseCase(repository, FakeMarket({})).execute("EUR", "trimestre", NOW)
    # El trimestre 2025-10..12 no está completo; los bloques completos
    # anteriores a Q3 son 2026-01..03 y 2026-04..06.
    assert (kpi.historical_average.periods, kpi.historical_average.from_ym,
            kpi.historical_average.to_ym) == (2, "2026-01", "2026-06")
    assert kpi.historical_average.ingresos == 75


def test_entradas_suma_ingresos_y_devoluciones_con_delta(repository):
    account = CreateAccountUseCase(repository, LedgerService()).execute(
        {"name": "Cash", "kind": "CASH", "currency": "EUR"})
    from application.use_cases.add_movement import AddMovementUseCase
    add = AddMovementUseCase(repository, LedgerService())
    add.execute(account.id, {"tipo": "Nómina", "concepto": "Nómina", "total": 1000, "fecha": "2026-06-01"})
    add.execute(account.id, {"tipo": "Devolución", "concepto": "Super", "total": 20, "fecha": "2026-06-02"})
    add.execute(account.id, {"tipo": "Nómina", "concepto": "Nómina", "total": 1100, "fecha": "2026-07-01"})
    add.execute(account.id, {"tipo": "Devolución", "concepto": "Super", "total": 50, "fecha": "2026-07-02"})
    add.execute(account.id, {"tipo": "Ingreso", "concepto": "Extra", "total": 25, "fecha": "2026-07-03"})
    add.execute(account.id, {"tipo": "Gasto", "concepto": "Super", "total": 100, "fecha": "2026-07-04"})

    kpi = compute_kpis(repository.load(account.id), "mes", NOW, kind=AccountKind.CASH)

    assert (kpi.ingresos, kpi.devoluciones, kpi.entradas) == (1125, 50, 1175)
    assert kpi.entradas_delta.diff == 155
    assert (kpi.gastos, kpi.balance) == (50, 1075)


@pytest.fixture
def owner(tmp_path, monkeypatch):
    monkeypatch.setenv("BORJA_ACCOUNTS_DB", str(tmp_path / "accounts.db"))
    monkeypatch.setenv("BORJA_ACCOUNTS_REFERENCE_NOW", "2026-07-15T12:00:00+00:00")
    runtime = runpy.run_path(str(ROOT / "app/main.py"))
    with TestClient(runtime["app"]) as client:
        yield client


def test_http_kpis_cash_incluye_entradas_sin_cambiar_los_campos_previos(owner):
    client = owner
    account = client.post("/api/accounts", json={"name": "Cash", "kind": "CASH", "currency": "EUR"}).json()["id"]
    for tipo, total, fecha in [("Nómina", 1000, "2026-06-01"), ("Devolución", 20, "2026-06-02"),
                               ("Nómina", 1100, "2026-07-01"), ("Devolución", 50, "2026-07-02")]:
        assert client.post(f"/api/movimiento/{account}", json={
            "fecha": fecha, "tipo": tipo, "concepto": "Sintetico", "total": total}).status_code == 200

    result = client.get(f"/api/accounts/{account}/kpis").json()

    assert (result["ingresos"], result["devoluciones"], result["entradas"]) == (1100, 50, 1150)
    assert result["entradasDelta"] == {"diff": 130}
    assert result["gastos"] == -50 and result["balance"] == 1150
