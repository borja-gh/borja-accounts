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


def add(client, account, tipo, concepto, total, subconcepto=None, fecha="2026-03-05T12:37:49.123456", *, currency=None):
    data = {
        "fecha": fecha, "tipo": tipo, "concepto": concepto, "subconcepto": subconcepto, "total": total,
    }
    if currency is not None:
        data["currency"] = currency
    return client.post(f"/api/movimiento/{account}", json=data)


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
        {"subconcepto": "Lavado", "gastosBrutos": [20.0], "devoluciones": [0.0], "gastos": [20.0]},
        {"subconcepto": "Seguro", "gastosBrutos": [0.0], "devoluciones": [425.12], "gastos": [-425.12]},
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
    before = repository.load(cash)[-1]
    assert edit(client, cash, historical, subconcepto="Referencia").status_code == 200
    response = edit(client, cash, movements(client, cash)[-1], tipo="Gasto")
    assert response.json() == {"ok": True, "saldo": 70}
    reclassified = repository.load(cash)[-1]
    assert (reclassified.type, reclassified.amount, reclassified.concept, reclassified.subconcept,
            reclassified.occurred_at, reclassified.id, reclassified.transfer_link_id) == (
        "Gasto", 10, "Salida histórica", "Referencia", before.occurred_at, before.id, None)
    assert edit(client, cash, movements(client, cash)[-1], tipo="Transferencia").status_code == 400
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


def test_mixed_type_and_currency_changes_use_global_index_and_etag(owner):
    client, repository = owner
    account = create_account(client, "Caja mixta", currency="MIXED")
    assert add(client, account, "Ingreso", "Anterior", 80, fecha="2026-03-04", currency="USD").status_code == 200
    assert add(client, account, "Ingreso", "Coche", 425.123, "Seguro", currency="EUR").status_code == 200
    assert client.post("/api/transferencia", json={
        "origen": account, "destino": account, "total": 20, "fecha": "2026-03-06",
        "originCurrency": "EUR", "destinationCurrency": "USD", "exchangeRate": 1.25,
    }).status_code == 200

    _, original, _, incoming = movements(client, account)
    assert (original["_idx"], original["Moneda"], incoming["Moneda"]) == (1, "EUR", "USD")
    before = repository.load(account)[1]
    assert edit(client, account, {**original, "_idx": 0}, tipo="Devolución", currency="USD").status_code == 412
    assert edit(client, account, original, tipo="Devolución", currency="USD").json() == {"ok": True, "saldo": 530.12}
    assert edit(client, account, original, tipo="Ingreso", currency="EUR").status_code == 412
    _, refund, outgoing, incoming = movements(client, account)
    assert (refund["Tipo"], refund["Moneda"], refund["Subconcepto"], refund["Total"]) == (
        "Devolución", "USD", "Seguro", 425.123,
    )
    after = repository.load(account)[refund["_idx"]]
    assert (after.id, after.occurred_at) == (before.id, before.occurred_at)
    for row, changes in (
        (incoming, {"tipo": "Devolución"}),
        (incoming, {"currency": "EUR"}),
        (outgoing, {"total": 15}),
        (outgoing, {"concepto": "Otro destino"}),
    ):
        assert edit(client, account, row, **changes).status_code == 400
    assert edit(client, account, incoming, fecha="2026-03-07T12:23:34.654321", subconcepto="Cambio interno").status_code == 200
    assert edit(client, account, outgoing, subconcepto="Obsoleto").status_code == 412
    legs = [m for m in repository.load(account) if m.transfer_link_id is not None]
    assert [(m.type, m.currency, m.amount, m.exchange_rate) for m in legs] == [
        ("Transferencia", "EUR", 20, 1.25), ("Ingreso", "USD", 25, 1.25),
    ]
    assert {m.subconcept for m in legs} == {"Cambio interno"}
    assert {m.occurred_at.isoformat() for m in legs} == {"2026-03-07T12:23:34.654321"}
    refund = movements(client, account)[refund["_idx"]]
    assert edit(client, account, refund, tipo="Ingreso", currency="EUR", subconcepto=None).json() == {"ok": True, "saldo": 405.12}
    restored = repository.load(account)[refund["_idx"]]
    assert (restored.id, restored.occurred_at, restored.amount, restored.subconcept) == (
        before.id, before.occurred_at, 425.123, None,
    )


@pytest.mark.parametrize(("kind", "source", "settled"), [
    ("CASH", "Apuestas", "Apuestas_r"), ("INVESTMENT", "Inversión", "Inversión_r"),
])
def test_mixed_settlement_dependencies_use_original_currency_type_and_key(owner, kind, source, settled):
    client, _ = owner
    account = create_account(client, "Cuenta mixta", kind, currency="MIXED")
    assert add(client, account, source, "Serie", 30, "Uno", "2026-03-01", currency="USD").status_code == 200
    assert add(client, account, settled, "Serie", 50, "Uno", "2026-03-02", currency="USD").status_code == 200
    assert add(client, account, "Ingreso", "Serie", 60, "Uno", "2026-03-03", currency="EUR").status_code == 200
    assert add(client, account, source, "Serie", 40, "Uno", "2026-03-04", currency="EUR").status_code == 200
    usd_source, usd_return, eur_income, eur_source = movements(client, account)

    report_path = "apuestas" if kind == "CASH" else "carteras"
    report = f"/api/accounts/{account}/{report_path}?currency=USD"
    assert client.get(report).json()["totalPnL"] == 20
    assert edit(client, account, usd_source, currency="EUR").status_code == 400
    assert edit(client, account, usd_source, tipo="Ingreso", currency="EUR").status_code == 400
    assert edit(client, account, usd_source, concepto="Otra serie").status_code == 400
    assert client.get(report).json()["totalPnL"] == 20
    assert edit(client, account, eur_source, tipo="Ingreso").status_code == 200
    usd_source, usd_return, eur_income, eur_source = movements(client, account)
    assert edit(client, account, usd_return, currency="EUR").status_code == 400
    if kind == "CASH":
        assert edit(client, account, usd_source, subconcepto="Dos").status_code == 400
        assert edit(client, account, eur_source, tipo=source, subconcepto="Dos").status_code == 200
        eur_income = movements(client, account)[2]
        assert edit(client, account, eur_income, tipo=settled).status_code == 400
        assert add(client, account, source, "Serie", 40, "Uno", "2026-03-03", currency="EUR").status_code == 200
        eur_income = movements(client, account)[2]
        assert edit(client, account, eur_income, tipo=settled).status_code == 200
    else:
        assert edit(client, account, eur_source, tipo=source, subconcepto="Dos").status_code == 200
        eur_income = movements(client, account)[2]
        assert edit(client, account, eur_income, tipo=settled).status_code == 200


def test_linked_zero_leg_can_be_edited_but_new_fx_rounding_to_zero_is_rejected(owner):
    client, repository = owner
    account = create_account(client, "Caja mixta", currency="MIXED")
    transfer = {
        "origen": account, "destino": account, "total": 0.01, "fecha": "2026-03-06",
        "originCurrency": "USD", "destinationCurrency": "EUR",
    }
    rejected = client.post("/api/transferencia", json={**transfer, "exchangeRate": 0.4})
    assert rejected.status_code == 400
    assert "redondea a cero" in rejected.json()["error"]
    assert movements(client, account) == []
    assert client.post("/api/transferencia", json={**transfer, "exchangeRate": 0.6}).status_code == 200
    outgoing, incoming = repository.load(account)
    outgoing.exchange_rate = incoming.exchange_rate = 0.4
    incoming.amount = incoming.balance = 0
    repository.save(account, [outgoing, incoming])
    _, row = movements(client, account)
    assert row["Total"] == 0 and row["transferLinked"] and row["_linkedTransfer"]
    assert edit(client, account, row, total=0.01).status_code == 400
    response = edit(client, account, row, tipo="Ingreso", total=0, fecha="2026-03-13", subconcepto="Detalle")
    assert response.json() == {"ok": True, "saldo": 0}
    legs = repository.load(account)
    assert [(m.amount, m.currency) for m in legs] == [(0.01, "USD"), (0, "EUR")]
    assert {m.subconcept for m in legs} == {"Detalle"}
    assert {m.occurred_at.isoformat() for m in legs} == {"2026-03-13T00:00:00"}


def test_mixed_holding_rows_cannot_be_reclassified_or_claimed_by_an_ordinary_row(owner):
    client, repository = owner
    account = create_account(client, "Cartera mixta", "INVESTMENT", "MIXED")
    assert add(client, account, "Ingreso", "Fondos", 100, currency="USD").status_code == 200
    base = f"/api/accounts/{account}"
    holding = client.post(f"{base}/portfolio-holdings", json={
        "portfolio": "Core", "ticker": "SYN", "shares": 2, "price": 25, "fecha": "2026-03-07", "currency": "USD",
    })
    assert holding.status_code == 200
    purchase = next(row for row in movements(client, account) if row.get("holdingManaged"))
    assert edit(client, account, purchase, tipo="Ingreso", currency="EUR").status_code == 400
    sale = client.post(f"{base}/portfolio-holdings/close-position", json={
        "portfolio": "Core", "ticker": "SYN", "currency": "USD", "closePrice": 40, "fecha": "2026-03-09",
    })
    assert sale.json()["closed"] == 1
    purchase, returned = [row for row in movements(client, account) if row.get("holdingManaged")]
    assert [row["Tipo"] for row in (purchase, returned)] == ["Inversión", "Inversión_r"]
    for row in (purchase, returned):
        assert edit(client, account, row, tipo="Ingreso", currency="EUR").status_code == 400
        assert edit(client, account, row, currency="EUR").status_code == 400

    key = purchase["Concepto"]
    for currency in ("EUR", "USD"):
        assert add(client, account, "Ingreso", key, 100, fecha="2026-03-11", currency=currency).status_code == 200
    _, purchase, returned, eur, usd = movements(client, account)
    assert edit(client, account, usd, tipo="Inversión").status_code == 400
    assert edit(client, account, eur, tipo="Inversión").status_code == 200
    assert client.get(f"{base}/carteras?currency=USD").json()["totalPnL"] == 30
    assert [m.amount for m in repository.load(account) if m.currency == "USD" and m.type.startswith("Inversión")] == [50, 80]
