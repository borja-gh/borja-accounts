import os
import runpy
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from application.use_cases.add_movement import AddMovementUseCase
from application.use_cases.create_account import CreateAccountUseCase
from application.use_cases.get_consolidated_kpis import GetConsolidatedKPIsUseCase
from application.use_cases.transfer_between_accounts import TransferBetweenAccountsUseCase
from domain.entities import Movement
from domain.services.ledger import LedgerService
from domain.services.consolidated_kpi import account_flows, period_bounds, period_predicates, reconcile
from domain.value_objects import AccountKind
from infrastructure.persistence.sqlite.repository import SQLiteMovementRepository

NOW = datetime(2026, 7, 15, 12, tzinfo=timezone.utc)


@pytest.fixture
def owner(tmp_path, monkeypatch):
    monkeypatch.setenv("BORJA_ACCOUNTS_DB", str(tmp_path / "accounts.db"))
    monkeypatch.setenv("BORJA_ACCOUNTS_REFERENCE_NOW", "2026-03-20T12:00:00+00:00")
    runtime = runpy.run_path(str(Path(__file__).resolve().parents[1] / "app/main.py"))
    with TestClient(runtime["app"]) as client:
        yield client, runtime["repository"]


def create_account(client, name, kind="CASH", currency="EUR"):
    response = client.post("/api/accounts", json={"name": name, "kind": kind, "currency": currency})
    assert response.status_code == 200
    return response.json()["id"]


def add(client, account, tipo, concepto, total, fecha, subconcepto=None, currency=None):
    data = {"fecha": fecha, "tipo": tipo, "concepto": concepto, "subconcepto": subconcepto, "total": total}
    if currency is not None:
        data["currency"] = currency
    response = client.post(f"/api/movimiento/{account}", json=data)
    assert response.status_code == 200
    return response


def edit(client, account, row, **fields):
    return client.put(f"/api/movimiento/{account}", json={"idx": row["_idx"], **fields},
                      headers={"If-Match": row["_etag"]})


def movements(client, account):
    return client.get(f"/api/data/{account}?include_identity=true").json()


def test_cash_kpis_desglosan_salida_externa_y_retorno_parcial(owner):
    client, _ = owner
    account = create_account(client, "Synthetic cash")
    add(client, account, "Gasto", "Super", 100, "2026-02-10")
    add(client, account, "Devolución", "Super", 20, "2026-02-11")
    add(client, account, "Nómina", "Nómina", 1000, "2026-03-01")
    add(client, account, "Gasto", "Super", 200, "2026-03-05")
    add(client, account, "Transferencia", "A cuenta externa", 300, "2026-03-06")
    add(client, account, "Devolución", "A cuenta externa", 80, "2026-03-07")

    kpis = client.get(f"/api/accounts/{account}/kpis").json()

    assert (kpis["ingresos"], kpis["gastosBrutos"], kpis["devoluciones"], kpis["gastos"], kpis["balance"]) == (
        1000, 500, 80, 420, 580)
    assert kpis["ingresosDelta"] == {"diff": 1000}
    assert kpis["gastosBrutosDelta"] == {"diff": 400}
    assert kpis["devolucionesDelta"] == {"diff": 60}
    assert kpis["gastosDelta"] == {"diff": 340}
    assert kpis["balanceDelta"] == {"diff": 660}


def test_devolucion_grande_deja_neto_negativo_y_propaga_a_ranking_y_evolucion(owner):
    client, _ = owner
    account = create_account(client, "Synthetic cash")
    add(client, account, "Devolución", "Tienda", 500, "2026-03-05")

    kpis = client.get(f"/api/accounts/{account}/kpis").json()
    assert (kpis["gastosBrutos"], kpis["devoluciones"], kpis["gastos"], kpis["balance"]) == (0, 500, -500, 500)
    ranking = client.get(f"/api/accounts/{account}/gastos-ranking?range=1m&mode=total").json()
    assert (ranking["ranking"]["entries"][0]["concepto"], ranking["ranking"]["entries"][0]["valor"]) == ("Tienda", -500)
    evolution = client.get(f"/api/accounts/{account}/gastos-evolucion?range=1m").json()
    assert evolution["gastos"] == [-500]


def test_transferencias_enlazadas_son_neutras_en_kpis_y_ranking(owner):
    client, _ = owner
    origen = create_account(client, "Synthetic origen")
    destino = create_account(client, "Synthetic destino")
    add(client, origen, "Gasto", "Super", 10, "2026-03-05")
    assert client.post("/api/transferencia", json={
        "origen": origen, "destino": destino, "total": 400, "fecha": "2026-03-06",
    }).status_code == 200

    kpis = client.get(f"/api/accounts/{origen}/kpis").json()
    assert (kpis["gastosBrutos"], kpis["devoluciones"], kpis["gastos"], kpis["balance"]) == (10, 0, 10, -10)
    ranking = client.get(f"/api/accounts/{origen}/gastos-ranking?range=1m&mode=total").json()
    assert sum(entry["valor"] for entry in ranking["ranking"]["entries"]) == 10


def test_reclasificar_transferencia_externa_a_gasto_conserva_campos(owner):
    client, repository = owner
    account = create_account(client, "Synthetic cash", currency="USD")
    add(client, account, "Transferencia", "Cuenta externa", 425.123, "2026-03-05T12:37:49.123456", "Detalle")
    before = repository.load(account)[0]
    row = movements(client, account)[0]
    response = edit(client, account, row, tipo="Gasto")
    assert response.json() == {"ok": True, "saldo": -425.12}
    after = repository.load(account)[0]
    assert (after.type, after.amount, after.concept, after.subconcept, after.occurred_at,
            after.currency, after.id, after.transfer_link_id) == (
        "Gasto", 425.123, "Cuenta externa", "Detalle", before.occurred_at, "USD", before.id, None)
    assert client.get(f"/api/accounts/{account}/kpis?currency=USD").json()["gastosBrutos"] == 425.12
    assert edit(client, account, movements(client, account)[0], tipo="Devolución").status_code == 200


def test_transferencia_externa_no_se_reclasifica_a_otros_tipos_ni_en_inversion(owner):
    client, _ = owner
    cash = create_account(client, "Synthetic cash")
    add(client, cash, "Transferencia", "Cuenta externa", 10, "2026-03-05")
    row = movements(client, cash)[0]
    assert edit(client, cash, row, tipo="Devolución").status_code == 400
    assert edit(client, cash, row, tipo="Ingreso").status_code == 400
    investment = create_account(client, "Synthetic investment", kind="INVESTMENT")
    add(client, investment, "Transferencia", "Cuenta externa", 10, "2026-03-05")
    assert edit(client, investment, movements(client, investment)[0], tipo="Gasto").status_code == 400


class FakeMarket:
    def __init__(self, rates):
        self.rates = rates
        self.calls = []

    def get_fx_rate(self, base, quote):
        self.calls.append((base, quote))
        return self.rates.get((base, quote))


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


def test_consolidado_desglosa_por_cuenta_y_concilia_sin_doble_conteo(repository, ledger):
    cash = CreateAccountUseCase(repository, ledger).execute(
        {"name": "Cash", "kind": "CASH", "currency": "EUR"})
    inv = CreateAccountUseCase(repository, ledger).execute(
        {"name": "Inv", "kind": "INVESTMENT", "currency": "USD"})
    add_m = AddMovementUseCase(repository, ledger)
    add_m.execute(cash.id, {"tipo": "Gasto", "concepto": "Super", "total": 90, "fecha": "2026-06-10"})
    add_m.execute(cash.id, {"tipo": "Devolución", "concepto": "Super", "total": 10, "fecha": "2026-06-11"})
    add_m.execute(cash.id, {"tipo": "Nómina", "concepto": "Nómina", "total": 1000, "fecha": "2026-07-01"})
    add_m.execute(cash.id, {"tipo": "Gasto", "concepto": "Super", "total": 200, "fecha": "2026-07-05"})
    add_m.execute(cash.id, {"tipo": "Devolución", "concepto": "Super", "total": 50, "fecha": "2026-07-06"})
    add_m.execute(cash.id, {"tipo": "Transferencia", "concepto": "A cuenta externa", "total": 100, "fecha": "2026-07-07"})
    add_m.execute(cash.id, {"tipo": "Apuestas", "concepto": "Ronda", "total": 40, "fecha": "2026-07-09"})
    add_m.execute(inv.id, {"tipo": "Ingreso", "concepto": "Fondos", "total": 200, "fecha": "2026-07-04"})
    add_m.execute(inv.id, {"tipo": "Gasto", "concepto": "Comisión", "total": 30, "fecha": "2026-07-05"})
    add_m.execute(inv.id, {"tipo": "Inversión", "concepto": "Fondo", "total": 1000, "fecha": "2026-07-02"})
    add_m.execute(inv.id, {"tipo": "Inversión_r", "concepto": "Fondo", "total": 1150, "fecha": "2026-07-10"})
    TransferBetweenAccountsUseCase(repository, ledger, {cash.id, inv.id}).execute(
        {"origen": cash.id, "destino": inv.id, "total": 300, "fecha": "2026-07-08", "exchangeRate": 1.1})
    market = FakeMarket({("USD", "EUR"): 0.9})

    kpi = GetConsolidatedKPIsUseCase(repository, market).execute("EUR", "mes", NOW)

    assert (kpi.ingresos_cash, kpi.ingresos_pnl, kpi.ingresos) == (1000, 135, 1135)
    assert (kpi.gastos_brutos, kpi.devoluciones, kpi.gastos, kpi.balance) == (300, 50, 250, 885)
    assert (kpi.ingresos_cash_delta, kpi.ingresos_pnl_delta) == (1000, 135)
    assert (kpi.gastos_brutos_delta, kpi.devoluciones_delta) == (210, 40)
    assert market.calls == [("USD", "EUR")]
    by_id = {row.account_id: row for row in kpi.desglose}
    cash_row = by_id[cash.id]
    assert (cash_row.currency, cash_row.rate, cash_row.ingresos_cash, cash_row.ingresos_pnl,
            cash_row.gastos_brutos, cash_row.devoluciones, cash_row.gastos, cash_row.balance,
            cash_row.balance_convertido) == ("EUR", 1.0, 1000, 0, 300, 50, 250, 750, 750)
    assert cash_row.conciliacion == type(cash_row.conciliacion)(
        saldo_inicial=-80, transferencias_entrantes=0, transferencias_salientes=300, otros=-40, saldo_final=330)
    inv_row = by_id[inv.id]
    assert (inv_row.currency, inv_row.rate, inv_row.ingresos_pnl, inv_row.gastos, inv_row.balance,
            inv_row.balance_convertido) == ("USD", 0.9, 150, 0, 150, 135)
    assert inv_row.conciliacion == type(inv_row.conciliacion)(
        saldo_inicial=0, transferencias_entrantes=330, transferencias_salientes=0, otros=170, saldo_final=650)
    for row in kpi.desglose:
        c = row.conciliacion
        assert round(c.saldo_inicial + row.balance + c.transferencias_entrantes
                     - c.transferencias_salientes + c.otros, 2) == c.saldo_final


def test_conciliacion_investment_salida_sin_enlace_en_salientes():
    movements = [
        Movement(account_id="inv", occurred_at=datetime(2026, 3, 3), type="Transferencia",
                 concept="A externa", amount=200, balance=-200, currency="USD"),
        Movement(account_id="inv", occurred_at=datetime(2026, 3, 4), type="Gasto",
                 concept="Comisión", amount=30, balance=-230, currency="USD"),
    ]
    reference_local = datetime(2026, 3, 20, tzinfo=timezone.utc).astimezone(
        __import__("zoneinfo").ZoneInfo("Europe/Madrid"))
    bounds = period_bounds("mes", reference_local)
    curr_in, _ = period_predicates("mes", reference_local)
    flows = account_flows(AccountKind.INVESTMENT, movements, curr_in)
    result = reconcile(AccountKind.INVESTMENT, movements, flows, bounds)
    assert result == type(result)(saldo_inicial=0, transferencias_entrantes=0,
                                  transferencias_salientes=200, otros=-30, saldo_final=-230)


def test_conciliacion_apertura_con_mes_posterior_vacio():
    movements = [
        Movement(account_id="cash", occurred_at=datetime(2026, 1, 5), type="Saldo Inicial",
                 concept="Apertura", amount=500, balance=500, currency="EUR"),
    ]
    reference_local = datetime(2026, 3, 20, tzinfo=timezone.utc).astimezone(
        __import__("zoneinfo").ZoneInfo("Europe/Madrid"))
    bounds = period_bounds("mes", reference_local)
    curr_in, _ = period_predicates("mes", reference_local)
    flows = account_flows(AccountKind.CASH, movements, curr_in)
    result = reconcile(AccountKind.CASH, movements, flows, bounds)
    assert result == type(result)(saldo_inicial=500, transferencias_entrantes=0,
                                  transferencias_salientes=0, otros=0, saldo_final=500)


def test_conciliacion_cuenta_apertura_una_sola_vez():
    movements = [
        Movement(account_id="cash", occurred_at=datetime(2026, 1, 5), type="Saldo Inicial",
                 concept="Apertura", amount=500, balance=500, currency="EUR"),
        Movement(account_id="cash", occurred_at=datetime(2026, 3, 3), type="Gasto",
                 concept="Super", amount=50, balance=450, currency="EUR"),
    ]
    bounds = period_bounds("mes", datetime(2026, 3, 20, tzinfo=timezone.utc).astimezone(
        __import__("zoneinfo").ZoneInfo("Europe/Madrid")))
    curr_in, _ = period_predicates("mes", datetime(2026, 3, 20, tzinfo=timezone.utc).astimezone(
        __import__("zoneinfo").ZoneInfo("Europe/Madrid")))
    flows = account_flows(AccountKind.CASH, movements, curr_in)
    result = reconcile(AccountKind.CASH, movements, flows, bounds)
    assert result == type(result)(saldo_inicial=500, transferencias_entrantes=0,
                                  transferencias_salientes=0, otros=0, saldo_final=450)
    assert round(result.saldo_inicial + flows.ingresos_cash + flows.ingresos_pnl - flows.gastos
                 + result.transferencias_entrantes - result.transferencias_salientes + result.otros, 2) == result.saldo_final
