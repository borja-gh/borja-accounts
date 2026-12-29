import runpy
import sqlite3
import sys
from dataclasses import replace
from pathlib import Path

import pandas as pd
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from application.use_cases.holding_sale import record_holding_sale
from domain.services.ledger import LedgerService
from domain.services.portfolio_holdings import compute_open_portfolios
from infrastructure.persistence.sqlite.repository import SQLiteMovementRepository


@pytest.fixture
def investment(tmp_path, monkeypatch):
    database = tmp_path / "commissions.db"
    monkeypatch.setenv("BORJA_ACCOUNTS_DB", str(database))
    monkeypatch.setenv("BORJA_ACCOUNTS_REFERENCE_NOW", "2026-07-15T12:00:00+02:00")
    app = runpy.run_path(str(ROOT / "app/main.py"))["app"]
    with TestClient(app) as client:
        response = client.post("/api/accounts", json={
            "name": "Synthetic", "kind": "INVESTMENT", "currency": "EUR", "initialBalance": 1000,
        })
        assert response.status_code == 200
        yield client, response.json()["id"], database


def _buy(client, base, **fields):
    response = client.post(base, json={
        "portfolio": "Core", "ticker": "SYN", "shares": 4.25, "price": 100.1234,
        "fecha": "2026-05-01", **fields,
    })
    assert response.status_code == 200, response.text
    return response.json()


def test_purchase_and_sale_commissions_flow_through_cash_ledger_and_history(investment):
    client, account, database = investment
    account_url = f"/api/accounts/{account}"
    base = account_url + "/portfolio-holdings"
    response = client.post(base, json={
        "portfolio": "Core", "ticker": "SYN", "shares": 10, "price": 100, "buyCommission": 0.01,
    })
    assert response.status_code == 400
    bought = _buy(client, base, buyCommission=0.35)
    assert (bought["capital"], bought["caja"], bought["buyCommission"]) == (425.87, 574.13, 0.35)
    lot = f"{base}/{bought['id']}"
    edited = client.patch(lot, json={"buyCommission": 2.15})
    assert edited.json()["capital"] == 427.67
    assert client.patch(lot, json={"buyCommission": 600}).status_code == 400
    assert client.put(lot, json={"currentPrice": 105}).status_code == 200
    report = client.get(account_url + "/carteras").json()
    detail = report["openPositions"][0]["holdings"][0]
    assert (detail["avgPrice"], detail["capital"], detail["buyCommission"], detail["pnl"]) == (100.1234, 427.67, 2.15, 18.58)
    kpis = client.get(account_url + "/investment-kpis?period=año").json()
    assert (kpis["saldo"], kpis["caja"], kpis["saldoPreventa"]) == (1000, 572.33, 1018.58)

    assert client.put(lot, json={"saleCommission": 1.47}).status_code == 400
    assert client.put(lot, json={"closePrice": 110, "fecha": "2026-04-30"}).status_code == 400
    sold = client.put(lot, json={"closePrice": 110.1234, "saleCommission": 1.47, "fecha": "2026-06-01T10:00"})
    assert (sold.json()["closePrice"], sold.json()["proceeds"], sold.json()["saleCommission"]) == (110.1234, 466.55, 1.47)
    assert client.put(lot, json={"saleCommission": 500}).status_code == 400
    assert client.put(lot, json={"closePrice": None}).status_code == 400
    corrected = client.put(lot, json={"closePrice": 115.1234, "saleCommission": 2.11})
    assert corrected.json()["proceeds"] == 487.16
    assert client.patch(lot, json={"buyCommission": 1.15}).json()["capital"] == 426.67
    assert client.put(lot, json={"note": "Synthetic sale"}).json()["saleCommission"] == 2.11

    history = client.get(base + "/closed").json()[0]
    assert (history["proceeds"], history["capital"], history["pnl"], history["closedAt"]) == (
        487.16, 426.67, 60.49, "2026-06-01T10:00:00",
    )
    assert (history["buyCommission"], history["saleCommission"]) == (1.15, 2.11)
    report = client.get(account_url + "/carteras").json()
    assert report["openCount"] == 0
    assert report["closedPositions"][0]["devuelto"] == 487.16
    assert report["totalPnL"] == 60.49
    kpis = client.get(account_url + "/investment-kpis?period=año").json()
    assert (kpis["saldo"], kpis["caja"], kpis["enCarteras"], kpis["pnl"]) == (1060.49, 1060.49, 0, 60.49)

    repository = SQLiteMovementRepository(str(database))
    holding = repository.list_portfolio_holdings(account)[0]
    assert (holding.price_usd, holding.close_price_usd, holding.buy_commission, holding.sale_commission) == (
        100.1234, 115.1234, 1.15, 2.11,
    )
    movements = [(m.type, m.amount) for m in repository.load(account)]
    assert sorted(movements) == [("Inversión", 426.67), ("Inversión_r", 487.16), ("Saldo Inicial", 1000)]


def test_execution_precision_survives_note_and_date_edits(investment):
    client, account, database = investment
    account_url = f"/api/accounts/{account}"
    base = account_url + "/portfolio-holdings"
    bought = _buy(client, base, shares=1, price=17.12498765, buyCommission=0.37381152)
    assert (bought["capital"], bought["buyCommission"]) == (17.50, 0.37381152)
    lot = f"{base}/{bought['id']}"
    assert client.patch(lot, json={"price": 17.11498765}).json()["capital"] == 17.49
    assert client.patch(lot, json={"buyCommission": 0.37000111}).json()["capital"] == 17.48
    assert client.patch(lot, json={"contributedAt": "2026-05-02"}).status_code == 200
    detail = client.get(account_url + "/carteras").json()["openPositions"][0]["holdings"][0]
    assert (detail["avgPrice"], detail["buyCommission"], detail["capital"]) == (17.11498765, 0.37000111, 17.48)

    terms = {"closePrice": 1614.935274, "saleCommission": 0.37381152}
    sold = client.put(lot, json={**terms, "fecha": "2026-06-01T10:00"})
    assert sold.status_code == 200, sold.text
    assert (sold.json()["closePrice"], sold.json()["saleCommission"], sold.json()["proceeds"]) == (
        1614.935274, 0.37381152, 1614.56,
    )
    assert client.put(lot, json={"note": "Synthetic execution"}).status_code == 200
    dated = client.put(lot, json={"fecha": "2026-06-02T09:00"})
    assert dated.json()["proceeds"] == 1614.56

    history = client.get(base + "/closed").json()[0]
    assert (history["avgPrice"], history["buyCommission"], history["contributedAt"]) == (
        17.11498765, 0.37000111, "2026-05-02 00:00:00",
    )
    assert {field: history[field] for field in terms} == terms
    assert (history["proceeds"], history["pnl"], history["closedAt"]) == (1614.56, 1597.08, "2026-06-02T09:00:00")
    repository = SQLiteMovementRepository(str(database))
    holding = repository.list_portfolio_holdings(account)[0]
    assert holding.note == "Synthetic execution"
    sale = next(m for m in repository.load(account) if m.type == "Inversión_r")
    assert sale.amount == 1614.56
    kpis = client.get(account_url + "/investment-kpis?period=año").json()
    assert (kpis["saldo"], kpis["caja"]) == (2597.08, 2597.08)

    corrected = client.put(lot, json={"closePrice": 1614.94527413, "saleCommission": 0.37381153})
    assert (corrected.json()["closePrice"], corrected.json()["saleCommission"], corrected.json()["proceeds"]) == (
        1614.94527413, 0.37381153, 1614.57,
    )


def test_grouped_close_preserves_fractional_commission(investment):
    client, account, _ = investment
    base = f"/api/accounts/{account}/portfolio-holdings"
    ids = [_buy(client, base, shares=shares, price=8)["id"] for shares in (1, 2, 3)]
    response = client.post(base + "/close-position", json={
        "portfolio": "Core", "ticker": "SYN", "closePrice": 10.12345678,
        "saleCommission": 0.37381153, "fecha": "2026-06-01",
    })
    assert response.status_code == 200, response.text
    history = {h["id"]: h for h in client.get(base + "/closed").json()}
    assert [history[lot]["closePrice"] for lot in ids] == [10.12345678] * 3
    assert [history[lot]["saleCommission"] for lot in ids] == [0.06230192, 0.12460384, 0.18690577]
    assert [history[lot]["proceeds"] for lot in ids] == [10.06, 20.12, 30.18]


def test_grouped_close_conserves_cents_and_rolls_back_invalid_batch(investment):
    client, account, _ = investment
    base = f"/api/accounts/{account}/portfolio-holdings"
    ids = [_buy(client, base, shares=shares, price=8, buyCommission=0.01)["id"] for shares in (1, 2, 3)]
    other_one = _buy(client, base, ticker="OTH", shares=1, price=8)["id"]
    other_two = _buy(client, base, ticker="OTH", shares=2, price=8)["id"]
    grouped = client.post(base + "/close-position", json={
        "portfolio": "Core", "ticker": "SYN", "closePrice": 10, "saleCommission": 0.05, "fecha": "2026-06-01",
    })
    assert grouped.status_code == 200
    history = {h["id"]: h for h in client.get(base + "/closed").json()}
    assert [history[lot]["saleCommission"] for lot in ids] == [0.01, 0.02, 0.02]
    assert [history[lot]["proceeds"] for lot in ids] == [9.99, 19.98, 29.98]
    report = client.get(f"/api/accounts/{account}/carteras").json()
    assert report["closedPositions"][0]["Concepto"] == "Core · SYN"
    assert report["closedPositions"][0]["devuelto"] == 59.95
    assert report["totalPnL"] == 11.92

    payload = {
        "portfolio": "Core", "fecha": "2026-06-02", "prices": [
            {"holdingId": other_one, "closePrice": 10.00654321, "saleCommission": 0.15481152},
            {"holdingId": other_two, "closePrice": 10, "saleCommission": 20.01},
        ],
    }
    assert client.post(base + "/close-portfolio", json=payload).status_code == 400
    assert {h["id"]: h for h in client.get(base + "/closed").json()} == history
    payload["prices"][1]["saleCommission"] = 20
    assert client.post(base + "/close-portfolio", json=payload).status_code == 200
    history = {h["id"]: h for h in client.get(base + "/closed").json()}
    assert (history[other_one]["closePrice"], history[other_one]["saleCommission"]) == (10.00654321, 0.15481152)
    assert (history[other_one]["proceeds"], history[other_two]["proceeds"]) == (9.85, 0)
    report = client.get(f"/api/accounts/{account}/carteras").json()
    assert report["closedPositions"][0]["devuelto"] == 69.80
    assert report["totalPnL"] == -2.23


def test_sale_view_uses_execution_precision_for_pnl(investment):
    client, account, database = investment
    base = f"/api/accounts/{account}/portfolio-holdings"
    bought = _buy(client, base, shares=48, price=8, buyCommission=0.35)
    _buy(client, base, ticker="OTH", shares=1, price=8)
    repository = SQLiteMovementRepository(str(database))
    holding = next(h for h in repository.list_portfolio_holdings(account) if h.id == bought["id"])
    sold = replace(holding, close_price_usd=10.126754, sale_commission=0.43)
    movements = repository.load(account)
    record_holding_sale(movements, sold, pd.Timestamp("2026-06-01"), recalculate_proceeds=True)
    movements.sort(key=lambda m: m.occurred_at)
    repository.save_holdings_and_movements(account, [sold], LedgerService().recalculate_balances(movements))

    views = compute_open_portfolios(repository.list_portfolio_holdings(account))
    sale_view = next(h for h in views[0].holdings if h.id == sold.id)
    assert sale_view.close_price_usd == 10.13
    sale = next(m for m in repository.load(account) if m.type == "Inversión_r")
    assert sale.amount == 485.65
    assert sale_view.pnl_usd == round(sale.amount - bought["capital"], 2) == 101.30
    history = client.get(base + "/closed").json()[0]
    assert (history["closePrice"], history["proceeds"], history["pnl"]) == (10.126754, 485.65, 101.30)


def test_legacy_migration_preserves_cost_returns_and_metadata(investment):
    client, account, database = investment
    base = f"/api/accounts/{account}/portfolio-holdings"
    bought = _buy(client, base, shares=2, price=100, capital=200.10, fee=1.5)
    lot = f"{base}/{bought['id']}"
    assert client.put(lot, json={"closePrice": 120, "fecha": "2026-06-01"}).status_code == 200
    with sqlite3.connect(database) as conn:
        conn.execute("ALTER TABLE portfolio_holdings DROP COLUMN buy_commission")
        conn.execute("ALTER TABLE portfolio_holdings DROP COLUMN sale_commission")
        conn.execute("UPDATE movements SET amount = 239, balance = 1038.90 WHERE type = 'Inversión_r'")
        original_movements = conn.execute("SELECT * FROM movements ORDER BY rowid").fetchall()
    for _ in range(2):
        repository = SQLiteMovementRepository(str(database))
        holding = repository.list_portfolio_holdings(account)[0]
        assert (holding.capital_usd, holding.close_price_usd, holding.fee_usd) == (200.10, 120, 1.5)
        assert (holding.buy_commission, holding.sale_commission) == (0, 0)
    with sqlite3.connect(database) as conn:
        assert conn.execute("SELECT * FROM movements ORDER BY rowid").fetchall() == original_movements
    assert client.put(lot, json={"note": "Legacy", "closePrice": 120, "saleCommission": 0}).status_code == 200
    assert client.put(lot, json={"fecha": "2026-06-02"}).status_code == 200
    history = client.get(base + "/closed").json()[0]
    assert (history["capital"], history["proceeds"], history["pnl"]) == (200.10, 239, 38.90)


def test_mixed_legacy_and_persisted_lots_do_not_duplicate_buy_cost(investment):
    client, account, database = investment
    with sqlite3.connect(database) as conn:
        conn.execute(
            "INSERT INTO portfolio_holdings (account_id, portfolio, ticker, company, shares, price_usd, "
            "capital_usd, contributed_at, source_file) VALUES (?, 'Core', 'LEG', 'Legacy', 1, 40, 40, '2026-05-01', 'test')",
            (account,),
        )
    _buy(client, f"/api/accounts/{account}/portfolio-holdings", shares=1, price=100, buyCommission=2)
    movements = client.get(f"/api/data/{account}").json()
    assert sorted(row["Total"] for row in movements if row["Tipo"] == "Inversión") == [40, 102]


@pytest.fixture
def mixed_investment(tmp_path, monkeypatch):
    database = tmp_path / "mixed_commissions.db"
    monkeypatch.setenv("BORJA_ACCOUNTS_DB", str(database))
    monkeypatch.setenv("BORJA_ACCOUNTS_REFERENCE_NOW", "2026-07-15T12:00:00+02:00")
    app = runpy.run_path(str(ROOT / "app/main.py"))["app"]
    with TestClient(app) as client:
        response = client.post("/api/accounts", json={
            "name": "Synthetic mixed", "kind": "INVESTMENT", "currency": "MIXED",
            "initialBalance": 1000, "initialCurrency": "USD",
        })
        assert response.status_code == 200, response.text
        account = response.json()["id"]
        opening = client.post(f"/api/movimiento/{account}", json={
            "tipo": "Ingreso", "concepto": "Apertura EUR", "total": 1000,
            "fecha": "2026-05-01", "currency": "EUR",
        })
        assert opening.status_code == 200, opening.text
        yield client, account, database


def test_mixed_account_settles_each_currency_natively(mixed_investment):
    client, account, database = mixed_investment
    base = f"/api/accounts/{account}/portfolio-holdings"
    usd = _buy(client, base, currency="USD", shares=2, price=50.12345678, buyCommission=0.37381152)
    eur = _buy(client, base, currency="EUR", shares=3, price=40.12345678, buyCommission=0.25)
    assert (usd["capital"], eur["capital"]) == (100.62, 120.62)
    usd_sale = client.put(f"{base}/{usd['id']}", json={
        "closePrice": 60.12345678, "saleCommission": 0.37381152, "fecha": "2026-06-01T10:00",
    })
    assert usd_sale.status_code == 200, usd_sale.text
    assert (usd_sale.json()["closePrice"], usd_sale.json()["proceeds"], usd_sale.json()["saleCommission"]) == (
        60.12345678, 119.87, 0.37381152,
    )
    eur_sale = client.put(f"{base}/{eur['id']}", json={
        "closePrice": 45.12345678, "saleCommission": 0.5, "fecha": "2026-06-01T10:00",
    })
    assert (eur_sale.json()["proceeds"], eur_sale.json()["saleCommission"]) == (134.87, 0.5)

    closed_usd = client.get(base + "/closed?currency=USD").json()
    closed_eur = client.get(base + "/closed?currency=EUR").json()
    assert [(h["id"], h["currency"], h["buyCommission"], h["saleCommission"], h["proceeds"]) for h in closed_usd] == [
        (usd["id"], "USD", 0.37381152, 0.37381152, 119.87),
    ]
    assert [(h["id"], h["currency"], h["buyCommission"], h["saleCommission"], h["proceeds"]) for h in closed_eur] == [
        (eur["id"], "EUR", 0.25, 0.5, 134.87),
    ]
    repository = SQLiteMovementRepository(str(database))
    assert sorted((m.type, m.amount, m.currency) for m in repository.load(account)) == sorted([
        ("Saldo Inicial", 1000, "USD"), ("Ingreso", 1000, "EUR"),
        ("Inversión", 100.62, "USD"), ("Inversión_r", 119.87, "USD"),
        ("Inversión", 120.62, "EUR"), ("Inversión_r", 134.87, "EUR"),
    ])
    holding = next(h for h in repository.list_portfolio_holdings(account) if h.id == eur["id"])
    assert client.patch(f"{base}/{eur['id']}", json={"buyCommission": 0.75}).json()["capital"] == 121.12
    assert client.patch(f"{base}/{usd['id']}", json={"buyCommission": 0.5}).json()["capital"] == 100.75
    assert client.put(f"{base}/{usd['id']}", json={"currency": "EUR"}).status_code == 400


def test_grouped_close_in_mixed_account_does_not_cross_currencies(mixed_investment):
    client, account, _ = mixed_investment
    base = f"/api/accounts/{account}/portfolio-holdings"
    ids = [_buy(client, base, currency="USD", shares=shares, price=8)["id"] for shares in (1, 2)]
    _buy(client, base, currency="EUR", ticker="EUR", shares=1, price=8)
    response = client.post(base + "/close-position", json={
        "portfolio": "Core", "ticker": "SYN", "currency": "USD",
        "closePrice": 10, "saleCommission": 0.05, "fecha": "2026-06-01",
    })
    assert response.status_code == 200, response.text
    history = {h["id"]: h for h in client.get(base + "/closed?currency=USD").json()}
    assert [history[lot]["saleCommission"] for lot in ids] == [0.02, 0.03]
    assert [history[lot]["proceeds"] for lot in ids] == [9.98, 19.97]
    assert client.get(base + "/closed?currency=EUR").json() == []


def test_legacy_db_with_closed_at_column_keeps_its_data(investment):
    client, account, database = investment
    base = f"/api/accounts/{account}/portfolio-holdings"
    bought = _buy(client, base, shares=2, price=100, fee=1.5)
    assert client.put(f"{base}/{bought['id']}", json={"closePrice": 120, "fecha": "2026-06-01"}).status_code == 200
    with sqlite3.connect(database) as conn:
        conn.execute("ALTER TABLE portfolio_holdings ADD COLUMN closed_at TEXT")
        conn.execute("UPDATE portfolio_holdings SET closed_at = '2026-06-01 00:00:00' WHERE id = ?", (bought["id"],))
        conn.execute("ALTER TABLE portfolio_holdings DROP COLUMN buy_commission")
        conn.execute("ALTER TABLE portfolio_holdings DROP COLUMN sale_commission")
    repository = SQLiteMovementRepository(str(database))
    holding = repository.list_portfolio_holdings(account)[0]
    assert (holding.capital_usd, holding.close_price_usd, holding.fee_usd, holding.currency) == (200, 120, 1.5, "EUR")
    assert (holding.buy_commission, holding.sale_commission) == (0, 0)
    with sqlite3.connect(database) as conn:
        assert conn.execute("SELECT closed_at FROM portfolio_holdings WHERE id = ?", (bought["id"],)).fetchone()[0] == "2026-06-01 00:00:00"
    history = client.get(base + "/closed").json()[0]
    assert (history["proceeds"], history["closedAt"]) == (240, "2026-06-01T00:00:00")
