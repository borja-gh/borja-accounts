import runpy
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from domain.entities import PortfolioHolding
from infrastructure.persistence.csv.repository import CSVMovementRepository
from infrastructure.persistence.sqlite.agent_schema import AGENT_SCHEMA
from infrastructure.persistence.sqlite.agent_tokens import AgentTokenRepository
from infrastructure.persistence.sqlite.repository import SQLiteMovementRepository
from scripts.migrate_csv_to_sqlite import migrate_accounts


@pytest.fixture
def api(tmp_path, monkeypatch):
    monkeypatch.setenv("BORJA_ACCOUNTS_DB", str(tmp_path / "test.db"))
    monkeypatch.setenv("BORJA_ACCOUNTS_REFERENCE_NOW", "2026-07-18T12:00:00+00:00")
    owner = runpy.run_path(str(ROOT / "app/main.py"))
    rates = {("EUR", "USD"): 1.25, ("USD", "EUR"): 0.8}
    monkeypatch.setattr(owner["market_data"], "get_fx_rate", lambda base, quote: rates[base, quote])
    return TestClient(owner["app"]), owner["repository"]


def create(client, name, kind="CASH", currency="MIXED", **opening):
    response = client.post("/api/accounts", json={"name": name, "kind": kind, "currency": currency, **opening})
    assert response.status_code == 200, response.json()
    return response.json()["id"]


def movement(client, account, currency=None, **fields):
    data = {"tipo": "Gasto", "concepto": "Compra", "total": 10, "fecha": "2026-07-03 09:00:00.123456", **fields}
    if currency is not None:
        data["currency"] = currency
    return client.post(f"/api/movimiento/{account}", json=data)


def test_legacy_migration_preserves_native_amounts_ids_versions_and_links(tmp_path):
    path = tmp_path / "pre-currency.db"
    outgoing, incoming, link = (str(uuid4()) for _ in range(3))
    with sqlite3.connect(path) as conn:
        conn.executescript("""
            CREATE TABLE accounts (id TEXT PRIMARY KEY, name TEXT, kind TEXT, currency TEXT);
            CREATE TABLE movements (
                id TEXT PRIMARY KEY, account_id TEXT, occurred_at TEXT, type TEXT, concept TEXT,
                amount REAL, balance REAL, exchange_rate REAL, transfer_link_id TEXT, subconcept TEXT
            );
            CREATE TABLE portfolio_holdings (
                id INTEGER PRIMARY KEY, account_id TEXT, portfolio TEXT, ticker TEXT, company TEXT,
                shares REAL, price_usd REAL, capital_usd REAL, fee_usd REAL, contributed_at TEXT, source_file TEXT
            );
            INSERT INTO portfolio_holdings
                (id,account_id,portfolio,ticker,company,shares,price_usd,capital_usd,contributed_at,source_file)
            VALUES (71,'broker','Core','SYN','Synthetic',2,45,90,'2026-07-03','test');
            CREATE TABLE cash_budgets (
                id INTEGER PRIMARY KEY, account_id TEXT, period_type TEXT, year INTEGER, month INTEGER,
                amount REAL, UNIQUE(account_id, period_type, year, month)
            );
            INSERT INTO accounts VALUES ('cash', 'Cash', 'CASH', 'EUR'), ('broker', 'Broker', 'INVESTMENT', 'USD');
            INSERT INTO cash_budgets VALUES (41, 'cash', 'month', 2026, 7, 150.25);
        """)
        conn.executescript(AGENT_SCHEMA)
        conn.executemany("INSERT INTO movements VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", [
            (outgoing, "cash", "2026-07-02 12:00:00.123456", "Transferencia", "A BROKER", 10, 90, 1.25, link, "Detalle"),
            (incoming, "broker", "2026-07-02 12:00:00.123456", "Ingreso", "Desde CASH", 12.5, 512.5, 1.25, link, "Detalle"),
        ])
        conn.execute("UPDATE agent_movement_versions SET version=4")
    repository = SQLiteMovementRepository(str(path))
    before = [(account.id, repository.load(account.id)) for account in repository.list_accounts()]
    cash, broker = [rows[0] for _, rows in before]
    assert (str(cash.id), str(broker.id)) == (outgoing, incoming)
    assert str(cash.transfer_link_id) == str(broker.transfer_link_id) == link
    assert (cash.currency, cash.amount, cash.balance) == ("EUR", 10, 90)
    assert (broker.currency, broker.amount, broker.balance) == ("USD", 12.5, 512.5)
    assert (cash.exchange_rate, broker.exchange_rate) == (1.25, 1.25)
    assert cash.occurred_at.microsecond == broker.occurred_at.microsecond == 123456
    assert repository.load_movement_versions("cash") == {outgoing: 4}
    assert repository.load_movement_versions("broker") == {incoming: 4}
    budget = repository.list_cash_budgets("cash")[0]
    holding = repository.list_portfolio_holdings("broker")[0]
    assert (budget.id, budget.amount, budget.currency) == (41, 150.25, "EUR")
    assert (holding.id, holding.capital_usd, holding.currency) == (71, 90, "USD")

    reopened = SQLiteMovementRepository(str(path))
    assert [(account.id, reopened.load(account.id)) for account in reopened.list_accounts()] == before
    assert reopened.load_movement_versions("broker") == {incoming: 4}
    with sqlite3.connect(path) as conn:
        conn.execute("UPDATE movements SET subconcept='Actualizado' WHERE id=?", (incoming,))
    assert reopened.load_movement_versions("broker") == {incoming: 5}


def test_account_opening_conversion_and_local_currency_reclassification(api):
    client, repository = api
    assert client.post("/api/accounts", json={
        "name": "Inv", "kind": "INVESTMENT", "currency": "MIXED", "initialBalance": 100,
    }).status_code == 400
    mixed = create(client, "Mixta", initialBalance=100, initialCurrency="USD")
    empty = create(client, "Inv", kind="INVESTMENT")
    fixed = create(client, "Fija", currency="EUR")
    assert movement(client, mixed).status_code == 400
    assert movement(client, mixed, "GBP").status_code == 400
    assert movement(client, fixed, "USD").status_code == 400
    assert movement(client, fixed).json() == {"ok": True, "saldo": -10, "conceptoNuevo": True}
    assert movement(client, mixed, "EUR", total=12).json()["saldo"] == -12
    assert movement(client, mixed, "USD", total=20).json()["saldo"] == 80
    assert client.get("/api/patrimonio").json() == {
        mixed: {"EUR": -12, "USD": 80}, empty: {"EUR": 0, "USD": 0}, fixed: -10,
    }

    data_path = f"/api/data/{mixed}?include_identity=true"
    eur = next(row for row in client.get(data_path).json() if row["Moneda"] == "EUR")
    before = repository.load(mixed)[eur["_idx"]]
    response = client.put(f"/api/movimiento/{mixed}", headers={"If-Match": eur["_etag"]}, json={
        "idx": eur["_idx"], "tipo": "Gasto", "concepto": "Compra original", "total": 12, "currency": "USD",
    })
    assert response.json() == {"ok": True, "saldo": 68}
    after = next(m for m in repository.load(mixed) if m.id == before.id)
    assert (after.amount, after.currency, after.occurred_at) == (12, "USD", before.occurred_at)
    assert repository.load_movement_versions(mixed)[str(before.id)] > int(eur["_etag"].split(":")[-1][:-1])
    assert client.get("/api/patrimonio").json()[mixed] == {"EUR": 0, "USD": 68}

    fixed_data = f"/api/data/{fixed}?include_identity=true"
    old_row = client.get(fixed_data).json()[0]
    assert "Moneda" not in old_row
    assert client.put(f"/api/accounts/{fixed}", json={"currency": "MIXED"}).json()["currency"] == "MIXED"
    assert client.get(fixed_data).json()[0] == {**old_row, "Moneda": "EUR"}
    assert client.put(f"/api/accounts/{fixed}", json={"currency": "EUR"}).status_code == 400
    summaries = {row["id"]: row for row in client.get("/api/accounts").json()}
    assert summaries[fixed]["balances"] == {"EUR": -10, "USD": 0}
    assert "saldo" not in summaries[fixed]


def test_reports_and_returns_use_native_currency_before_aggregation(api):
    client, _ = api
    cash = create(client, "Cash")
    inv = create(client, "Inv", "INVESTMENT")
    assert movement(client, cash, "EUR", total=10).status_code == 200
    assert movement(client, cash, "USD", tipo="Devolución").status_code == 200
    assert client.get(f"/api/accounts/{cash}/kpis?currency=USD").json()["gastos"] == -10
    assert movement(client, cash, "USD", total=30).status_code == 200
    assert movement(client, cash, "USD", tipo="Devolución", total=5).status_code == 200
    spent_usd = next(row for row in client.get(f"/api/data/{cash}").json() if row["Tipo"] == "Gasto" and row["Moneda"] == "USD")
    assert client.put(f"/api/movimiento/{cash}", json={
        "idx": spent_usd["_idx"], "tipo": "Gasto", "concepto": "Compra", "total": 30, "currency": "EUR",
    }).status_code == 200
    assert movement(client, cash, "USD", tipo="Ingreso", total=50).status_code == 200
    for selected, spend in (("EUR", 40), ("USD", -15)):
        base = f"/api/accounts/{cash}"
        budget = client.put(f"{base}/budget", json={
            "periodType": "month", "year": 2026, "month": 7, "amount": 50, "currency": selected,
        }).json()["budget"]
        report = client.get(f"{base}/budget-status?currency={selected}").json()
        assert (report["budgetId"], report["spent"], report["remaining"]) == (budget["id"], spend, 50 - spend)
        assert client.get(f"{base}/kpis?currency={selected}").json()["gastos"] == spend
        assert client.get(f"{base}/gastos-ranking?mode=total&currency={selected}").json()["ranking"]["entries"][0]["valor"] == spend
        assert client.get(f"{base}/gastos-evolucion?currency={selected}").json()["gastos"] == [spend]
        assert client.get(f"{base}/mensual-evolucion?currency={selected}").json()["gastos"][-1] == spend
    assert client.get(f"/api/accounts/{cash}/kpis").status_code == 400

    assert movement(client, cash, "EUR", tipo="Apuestas", concepto="Ronda", total=30).status_code == 200
    assert movement(client, cash, "USD", tipo="Apuestas_r", concepto="Ronda", total=60).status_code == 400
    assert movement(client, cash, "USD", tipo="Apuestas", concepto="Ronda", total=50).status_code == 200
    assert movement(client, cash, "EUR", tipo="Apuestas_r", concepto="Ronda", total=40).status_code == 200
    assert client.get(f"/api/accounts/{cash}/apuestas?currency=USD").json()["openTotal"] == 50
    assert client.get(f"/api/accounts/{cash}/apuestas?currency=EUR").json()["totalPnL"] == 10

    assert movement(client, inv, "EUR", tipo="Inversión", concepto="Legado", total=50).status_code == 200
    assert movement(client, inv, "USD", tipo="Inversión_r", concepto="Legado", total=200).status_code == 400
    assert movement(client, inv, "USD", tipo="Inversión", concepto="Legado", total=120).status_code == 200
    assert movement(client, inv, "USD", tipo="Inversión_r", concepto="Legado", total=200).status_code == 200
    assert client.get(f"/api/accounts/{inv}/investment-kpis?currency=USD").json()["saldo"] == 80
    assert client.get(f"/api/accounts/{inv}/saldo-evolucion?currency=USD").json()["actual"] == 80
    eur = client.get("/api/kpis/consolidated?currency=EUR").json()
    usd = client.get("/api/kpis/consolidated?currency=USD").json()
    assert (eur["ingresosCash"], eur["ingresosPnl"], eur["gastos"]) == (40, 64, 28)
    assert (usd["ingresosCash"], usd["ingresosPnl"], usd["gastos"]) == (50, 80, 35)


def test_holding_cash_and_portfolio_closures_are_separate(api):
    client, repository = api
    account = create(client, "Broker", "INVESTMENT", initialBalance=200, initialCurrency="USD")
    base = f"/api/accounts/{account}"
    holding = {"portfolio": "Core", "ticker": "SYN", "shares": 2, "price": 70, "fecha": "2026-07-03"}
    assert client.post(f"{base}/portfolio-holdings", json={**holding, "currency": "EUR"}).status_code == 400
    assert movement(client, account, "EUR", tipo="Ingreso", total=200).status_code == 200
    usd = client.post(f"{base}/portfolio-holdings", json={**holding, "currency": "USD"}).json()["id"]
    eur = client.post(f"{base}/portfolio-holdings", json={**holding, "currency": "EUR"}).json()["id"]
    assert client.patch(f"{base}/portfolio-holdings/{usd}", json={"capital": 210}).status_code == 400
    assert client.patch(f"{base}/portfolio-holdings/{usd}", json={"currency": "EUR"}).status_code == 400
    result = client.post(f"{base}/portfolio-holdings/close-position", json={
        "portfolio": "Core", "ticker": "SYN", "currency": "USD", "closePrice": 90, "fecha": "2026-07-08",
    })
    assert result.json()["closed"] == 1
    assert client.get(f"{base}/carteras?currency=EUR").json()["openTotal"] == 140
    assert client.get(f"{base}/carteras?currency=USD").json()["totalPnL"] == 40
    assert [h["id"] for h in client.get(f"{base}/portfolio-holdings/closed?currency=USD").json()] == [usd]
    assert client.get(f"{base}/portfolio-holdings/closed?currency=EUR").json() == []
    assert client.get("/api/patrimonio").json()[account] == {"EUR": 200, "USD": 240}
    assert all(m.currency == "USD" for m in repository.load(account) if f"#{usd}" in m.concept)
    assert repository.list_portfolio_holdings(account)[1].id == eur


def test_synthetic_holdings_keep_their_currency_after_conversion(api):
    client, repository = api
    account = create(client, "Broker", "INVESTMENT", "USD")
    repository.replace_portfolio_holdings(account, [
        PortfolioHolding(0, account, "Core", "SYN", "Synthetic", 2, 20, 40, "2026-07-03", "test"),
    ])
    synthetic = client.get(f"/api/data/{account}").json()[0]
    assert client.put(f"/api/accounts/{account}", json={"currency": "MIXED"}).status_code == 200
    assert client.get(f"/api/data/{account}").json() == [{**synthetic, "Moneda": "USD"}]
    row, = client.get(f"/api/data/{account}?include_identity=true").json()
    assert row["_idx"] is None and row["_etag"] is None
    assert client.put(f"/api/movimiento/{account}", json={
        "idx": row["_idx"], "tipo": "Ingreso", "currency": "EUR",
    }).status_code == 400
    assert repository.load(account) == []
    assert client.get(f"/api/accounts/{account}/investment-kpis?currency=EUR").json()["enCarteras"] == 0
    assert client.get(f"/api/accounts/{account}/investment-kpis?currency=USD").json()["enCarteras"] == 40
    assert movement(client, account, "USD", tipo="Ingreso", total=200).status_code == 200
    assert client.post(f"/api/accounts/{account}/portfolio-holdings", json={
        "portfolio": "Core", "ticker": "OTHER", "shares": 2, "price": 30, "currency": "USD", "fecha": "2026-07-04",
    }).status_code == 200
    investments = [row for row in client.get(f"/api/data/{account}").json() if row["Tipo"] == "Inversión"]
    assert sorted((row["Moneda"], row["Total"]) for row in investments) == [("USD", 40), ("USD", 60)]


def test_internal_fx_moves_cash_without_reporting_a_capital_contribution(api):
    client, _ = api
    account = create(client, "Broker", "INVESTMENT", initialBalance=200, initialCurrency="EUR")
    assert client.post("/api/transferencia", json={
        "origen": account, "destino": account, "originCurrency": "EUR", "destinationCurrency": "USD",
        "fecha": "2026-07-04", "total": 20, "exchangeRate": 1.25,
    }).status_code == 200
    base = f"/api/accounts/{account}/investment-kpis"
    eur = client.get(f"{base}?currency=EUR").json()
    usd = client.get(f"{base}?currency=USD").json()
    assert (eur["saldo"], eur["aportado"]) == (180, 0)
    assert (usd["saldo"], usd["aportado"]) == (25, 0)


def test_transfers_fixed_mixed_and_internal_keep_two_legs(api, monkeypatch):
    client, repository = api
    fixed = create(client, "Fija", currency="EUR", initialBalance=100)
    mixed = create(client, "Mixta")
    other = create(client, "Otra mixta")
    path = "/api/transferencia"
    outbound = {"origen": fixed, "destino": mixed, "total": 20, "fecha": "2026-07-04 08:42:00.456789"}
    assert client.post(path, json=outbound).status_code == 400
    assert client.post(path, json={**outbound, "destinationCurrency": "USD"}).status_code == 400

    original_save = repository.save
    with monkeypatch.context() as patch:
        def fail_second(account_id, rows):
            if account_id == mixed:
                raise RuntimeError("interrupción después de la primera pata")
            return original_save(account_id, rows)

        patch.setattr(repository, "save", fail_second)
        with pytest.raises(RuntimeError, match="primera pata"):
            client.post(path, json={**outbound, "destinationCurrency": "USD", "exchangeRate": 1.25})
    assert client.get("/api/patrimonio").json()[fixed] == 100
    assert repository.load(mixed) == []

    assert client.post(path, json={**outbound, "destinationCurrency": "USD", "exchangeRate": 1.25}).json() == {
        "ok": True, "saldo_origen": 80, "saldo_destino": 25,
    }
    out = next(m for m in repository.load(fixed) if m.transfer_link_id is not None)
    incoming = repository.load(mixed)[0]
    assert out.transfer_link_id == incoming.transfer_link_id and incoming.exchange_rate == 1.25
    assert (out.currency, incoming.currency, out.amount, incoming.amount) == ("EUR", "USD", 20, 25)
    row = client.get(f"/api/data/{mixed}?include_identity=true").json()[0]
    edited = {"idx": row["_idx"], "tipo": row["Tipo"], "concepto": row["Concepto"], "total": row["Total"], "currency": "USD",
              "fecha": "2026-07-05 08:42:00.345678", "subconcepto": "Detalle"}
    url = f"/api/movimiento/{mixed}"
    assert client.put(url, headers={"If-Match": row["_etag"]}, json={**edited, "total": 88}).status_code == 400
    assert client.put(url, headers={"If-Match": row["_etag"]}, json=edited).status_code == 200
    linked = [m for account_id in (fixed, mixed) for m in repository.load(account_id) if m.transfer_link_id == out.transfer_link_id]
    assert {m.id for m in linked} == {out.id, incoming.id}
    assert {m.subconcept for m in linked} == {"Detalle"}
    assert {m.occurred_at.microsecond for m in linked} == {345678}
    assert client.delete(f"{url}/{row['_idx']}", headers={"If-Match": row["_etag"]}).status_code == 412

    same = {**outbound, "origen": mixed, "destino": other, "originCurrency": "USD", "destinationCurrency": "USD"}
    assert client.post(path, json={**same, "exchangeRate": 99}).status_code == 200
    assert repository.load(other)[0].exchange_rate is None
    assert repository.load(other)[0].amount == 20
    internal = {**same, "destino": mixed, "destinationCurrency": "EUR", "total": 4}
    assert client.post(path, json={**internal, "destinationCurrency": "USD"}).status_code == 400
    assert client.post(path, json={**internal, "exchangeRate": 0.8}).status_code == 200
    row = next(r for r in client.get(f"/api/data/{mixed}?include_identity=true").json() if r["Moneda"] == "EUR")
    assert client.delete(f"{url}/{row['_idx']}", headers={"If-Match": row["_etag"]}).status_code == 200
    assert client.get("/api/patrimonio").json()[mixed] == {"EUR": 0, "USD": 5}
    assert client.delete(f"/api/movimiento/{other}/0").json()["saldo"] == 0
    assert client.get("/api/patrimonio").json()[mixed] == {"EUR": 0, "USD": 25}


@pytest.mark.parametrize("destination_mode", ["EUR", "MIXED"])
def test_transfer_from_mixed_usd_to_eur_in_another_account(api, destination_mode):
    client, repository = api
    origin = create(client, "Origen", initialBalance=50, initialCurrency="USD")
    destination = create(client, "Destino", currency=destination_mode)
    transfer = {"origen": origin, "destino": destination, "total": 10, "exchangeRate": 0.8, "fecha": "2026-07-04"}
    if destination_mode == "MIXED":
        transfer["destinationCurrency"] = "EUR"
    assert client.post("/api/transferencia", json=transfer).status_code == 400
    result = client.post("/api/transferencia", json={**transfer, "originCurrency": "USD"})
    assert result.json() == {"ok": True, "saldo_origen": 40, "saldo_destino": 8}
    out = next(m for m in repository.load(origin) if m.type == "Transferencia")
    incoming = repository.load(destination)[0]
    assert (out.currency, incoming.currency, out.amount, incoming.amount) == ("USD", "EUR", 10, 8)
    assert out.transfer_link_id == incoming.transfer_link_id


def test_agent_idempotency_versions_and_native_reports(api):
    client, repository = api
    account = create(client, "Agente")
    token = AgentTokenRepository(repository).issue(
        "Sintético", {account: ["movements:read", "movements:create", "movements:update", "expenses:read", "balances:read"]},
        datetime.now(timezone.utc) + timedelta(days=1),
    )
    headers = {"Authorization": f"Bearer {token['secret']}", "Idempotency-Key": "purchase"}
    base = f"/api/v1/accounts/{account}"
    data = {"type": "Gasto", "concept": "Compra", "amount": 14, "occurred_at": "2026-07-03T12:00:00.123456"}
    assert client.post(f"{base}/movements", json=data, headers=headers).status_code == 400
    created = client.post(f"{base}/movements", json={**data, "currency": "USD"}, headers=headers)
    assert created.status_code == 201
    assert client.post(f"{base}/movements", json={**data, "currency": "USD"}, headers=headers).json() == created.json()
    assert client.post(f"{base}/movements", json={**data, "currency": "EUR"}, headers=headers).status_code == 409
    selected = client.get(f"{base}/movements?currency=USD", headers=headers).json()["items"][0]
    assert (selected["currency"], selected["amount"]) == ("USD", 14)
    assert client.get(f"{base}/balance", headers=headers).status_code == 400
    assert client.get(f"{base}/balance?currency=USD", headers=headers).json()["balance"] == -14
    conditional = {**headers, "If-Match": created.headers["ETag"]}
    url = f"{base}/movements/{selected['id']}"
    assert client.patch(url, json={"currency": "EUR"}, headers=conditional).status_code == 200
    assert client.patch(url, json={"amount": 15}, headers=conditional).status_code == 412
    assert client.get(f"{base}/expenses?currency=EUR", headers=headers).json()["total"] == 14
    assert client.get(f"{base}/expenses?currency=USD", headers=headers).json()["total"] == 0
    assert str(repository.load(account)[0].id) == selected["id"]


@pytest.mark.parametrize(("mode", "currency"), [("EUR", "EUR"), ("USD", "USD"), ("MIXED", "EUR"), ("MIXED", "USD")])
def test_agent_creates_and_reclassifies_refunds_without_a_matching_expense(api, mode, currency):
    client, repository = api
    account = create(client, "Caja de agente", currency=mode)
    token = AgentTokenRepository(repository).issue(
        "Sintético", {account: ["movements:read", "movements:create", "movements:update", "expenses:read"]},
        datetime.now(timezone.utc) + timedelta(days=1),
    )
    headers = {"Authorization": f"Bearer {token['secret']}"}
    base = f"/api/v1/accounts/{account}"
    data = {"type": "Devolución", "concept": "Seguro", "subconcept": "Prima",
            "amount": 14.125, "occurred_at": "2026-07-03T12:00:00.123456"}
    if mode == "MIXED":
        data["currency"] = currency
    refund = client.post(f"{base}/movements", json=data, headers={**headers, "Idempotency-Key": "refund"})
    assert refund.status_code == 201
    income = client.post(f"{base}/movements", json={
        **data, "type": "Ingreso", "concept": "Otro reembolso", "amount": 6,
    }, headers={**headers, "Idempotency-Key": "income"})
    assert income.status_code == 201
    url = f"{base}/movements/{income.json()['id']}"
    conditional = {**headers, "If-Match": income.headers["ETag"]}
    assert client.patch(url, json={"type": "Devolución"}, headers=conditional).status_code == 200
    assert client.patch(url, json={"amount": 15}, headers=conditional).status_code == 412
    report = client.get(f"{base}/expenses?currency={currency}", headers=headers).json()
    assert report["total"] == -20.12
    assert {m.currency for m in repository.load(account)} == {currency}


def test_csv_round_trip_preserves_native_rows_and_linked_legs(api, tmp_path):
    client, repository = api
    mixed = create(client, "Mixta")
    fixed = create(client, "Fija", currency="EUR")
    assert movement(client, mixed, "EUR").status_code == 200
    assert client.post("/api/transferencia", json={
        "origen": fixed, "destino": mixed, "destinationCurrency": "USD", "total": 12, "exchangeRate": 1.25,
        "fecha": "2026-07-06",
    }).status_code == 200
    csv_repo = CSVMovementRepository({key: str(tmp_path / f"{key}.csv") for key in (mixed, fixed)})
    for key in (mixed, fixed):
        csv_repo.save(key, repository.load(key), repository.get_account(key).currency)
    imported = SQLiteMovementRepository(str(tmp_path / "import.db"))
    for key in (mixed, fixed):
        imported.create_account(repository.get_account(key))
    with pytest.raises(SystemExit, match="dos patas"):
        migrate_accounts(CSVMovementRepository({mixed: csv_repo.archivos[mixed]}), imported, False, False)
    assert imported.load(mixed) == []
    migrate_accounts(csv_repo, imported, False, False)
    assert [(m.currency, m.amount, m.balance) for m in imported.load(mixed)] == [
        ("EUR", 10, -10), ("USD", 15, 15),
    ]
    assert imported.load(mixed)[-1].transfer_link_id == imported.load(fixed)[-1].transfer_link_id
    assert imported.load(mixed)[-1].exchange_rate == 1.25

    Path(csv_repo.archivos[mixed]).write_text("Fecha,Tipo,Concepto,Total,Saldo\n2026-07-01,Gasto,Compra,20,-20\n")
    with pytest.raises(SystemExit, match="Elige EUR o USD"):
        migrate_accounts(csv_repo, imported, True, False)
    assert imported.load(mixed)[-1].amount == 15
    assert imported.load(fixed)[-1].amount == 12
