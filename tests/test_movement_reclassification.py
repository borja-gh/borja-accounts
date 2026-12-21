import runpy
from pathlib import Path

import pytest
from fastapi.testclient import TestClient


@pytest.fixture
def owner(tmp_path, monkeypatch):
    monkeypatch.setenv("BORJA_ACCOUNTS_DB", str(tmp_path / "accounts.db"))
    monkeypatch.setenv("BORJA_ACCOUNTS_REFERENCE_NOW", "2026-03-20T12:00:00+00:00")
    runtime = runpy.run_path(str(Path(__file__).resolve().parents[1] / "app/main.py"))
    with TestClient(runtime["app"]) as client:
        yield client, runtime["repository"]


def create_account(client, name, kind="CASH", currency="EUR", initial_balance=0):
    response = client.post("/api/accounts", json={
        "name": name, "kind": kind, "currency": currency, "initialBalance": initial_balance,
    })
    assert response.status_code == 200
    return response.json()["id"]


def add(client, account, tipo, concepto, total, subconcepto=None, fecha="2026-03-05T12:37:49.123456"):
    return client.post(f"/api/movimiento/{account}", json={
        "fecha": fecha, "tipo": tipo, "concepto": concepto, "subconcepto": subconcepto, "total": total,
    })


def edit(client, account, row, **fields):
    return client.put(f"/api/movimiento/{account}", json={"idx": row["_idx"], **fields},
                      headers={"If-Match": row["_etag"]})


def movements(client, account):
    return client.get(f"/api/data/{account}?include_identity=true").json()


@pytest.mark.parametrize("currency", ["EUR", "USD"])
def test_refund_reclassification_keeps_fields_and_updates_cash_reports(owner, currency):
    client, repository = owner
    account = create_account(client, "Synthetic cash", currency=currency)
    assert add(client, account, "Ingreso", "Coche", 425.123, "Seguro").status_code == 200
    assert add(client, account, "Gasto", "Coche", 20, "Lavado", "2026-03-05T12:37:49.234567").status_code == 200
    assert client.get(f"/api/accounts/{account}/kpis").json()["ingresos"] == 425.12
    before = repository.load(account)[0]
    response = edit(client, account, movements(client, account)[0], tipo="Devolución")
    assert response.json() == {"ok": True, "saldo": 405.12}
    after = repository.load(account)[0]
    assert (after.type, after.id, after.concept, after.subconcept, after.amount, after.occurred_at) == (
        "Devolución", before.id, "Coche", "Seguro", 425.123, before.occurred_at,
    )
    assert after.occurred_at.microsecond == 123456
    kpis = client.get(f"/api/accounts/{account}/kpis").json()
    assert (kpis["saldo"], kpis["ingresos"], kpis["gastos"], kpis["balance"]) == (405.12, 0, -405.12, 405.12)
    evolution = client.get(f"/api/accounts/{account}/gastos-evolucion?range=1m").json()
    assert evolution["gastos"] == [-405.12]
    assert evolution["conceptos"][0]["subconceptos"] == [
        {"subconcepto": "Lavado", "gastos": [20.0]}, {"subconcepto": "Seguro", "gastos": [-425.12]},
    ]
    assert client.get(f"/api/accounts/{account}/gastos-ranking?range=1m&mode=total").json()["ranking"]["entries"][0]["valor"] == -405.12
    assert add(client, account, "Devolución", "Viaje", 10).status_code == 200
    assert edit(client, account, movements(client, account)[0], tipo="Gasto").json()["saldo"] == -435.12


def test_transfer_and_opening_protection_and_legacy_transfer_behavior(owner):
    client, repository = owner
    cash = create_account(client, "Synthetic cash", initial_balance=100)
    other = create_account(client, "Synthetic other")
    transfer = client.post("/api/transferencia", json={
        "origen": cash, "destino": other, "total": 40, "fecha": "2030-03-05T12:00:00",
    })
    assert transfer.status_code == 200
    opening, outgoing = movements(client, cash)
    incoming, = movements(client, other)
    assert outgoing["_linkedTransfer"] and incoming["_linkedTransfer"]
    for row, account in ((opening, cash), (outgoing, cash), (incoming, other)):
        assert edit(client, account, row, tipo="Devolución").status_code == 400
    assert edit(client, other, incoming, subconcepto="Referencia").status_code == 200
    assert repository.load(cash)[1].transfer_link_id == repository.load(other)[0].transfer_link_id
    assert repository.load(other)[0].amount == 40
    assert add(client, cash, "Ingreso", "Desde el trabajo", 20).status_code == 200
    ordinary = next(row for row in movements(client, cash) if row["Concepto"] == "Desde el trabajo")
    assert edit(client, cash, ordinary, tipo="Transferencia").status_code == 400
    assert add(client, cash, "Transferencia", "Salida histórica", 10, fecha="2030-03-06").status_code == 200
    historical = movements(client, cash)[-1]
    assert not historical["_linkedTransfer"]
    assert edit(client, cash, historical, subconcepto="Referencia").status_code == 200
    assert edit(client, cash, movements(client, cash)[-1], tipo="Gasto").status_code == 400
    linked = next(row for row in movements(client, cash) if row["_linkedTransfer"])
    assert client.delete(f"/api/movimiento/{cash}/{linked['_idx']}", headers={"If-Match": linked["_etag"]}).status_code == 200
    assert not repository.load(other)
    assert repository.load(cash)[-1].concept == "Salida histórica"


def test_reclassification_keeps_bet_and_investment_sources(owner):
    client, _ = owner
    cash = create_account(client, "Cash")
    investment = create_account(client, "Investment", "INVESTMENT")
    for account, source, settled in ((cash, "Apuestas", "Apuestas_r"), (investment, "Inversión", "Inversión_r")):
        assert add(client, account, "Ingreso", "Serie", 50, "1").status_code == 200
        assert edit(client, account, movements(client, account)[0], tipo=settled).status_code == 400
        assert edit(client, account, movements(client, account)[0], tipo=source).status_code == 200
        assert add(client, account, "Ingreso", "Serie", 60, "1", "2026-03-06").status_code == 200
        assert edit(client, account, movements(client, account)[1], tipo=settled).status_code == 200
        assert edit(client, account, movements(client, account)[0], tipo="Gasto").status_code == 400
        assert edit(client, account, movements(client, account)[0], concepto="Otro").status_code == 400
        if account == cash:
            assert add(client, account, settled, "Serie", 40, "1").status_code == 400
            assert edit(client, account, movements(client, account)[0], subconcepto="2").status_code == 400
        else:
            assert edit(client, account, movements(client, account)[1], tipo="Devolución").status_code == 400
