import os
import runpy
import sqlite3
import sys
import tempfile
import threading
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from application.use_cases.add_movement import AddMovementUseCase
from application.use_cases.create_account import CreateAccountUseCase
from application.use_cases.create_portfolio_holding import CreatePortfolioHoldingUseCase
from application.use_cases.get_currency_options import GetCurrencyOptionsUseCase
from application.use_cases.update_account_theme import UpdateAccountThemeUseCase
from application.use_cases.update_portfolio_holding import UpdatePortfolioHoldingUseCase
from domain.services.ledger import LedgerService
from infrastructure.persistence.sqlite.repository import SQLiteMovementRepository

ROOT = Path(__file__).resolve().parents[1]


@pytest.fixture
def owner(tmp_path, monkeypatch):
    monkeypatch.setenv("BORJA_ACCOUNTS_DB", str(tmp_path / "accounts.db"))
    monkeypatch.setenv("BORJA_ACCOUNTS_REFERENCE_NOW", "2026-03-20T12:00:00+00:00")
    runtime = runpy.run_path(str(ROOT / "app/main.py"))
    with TestClient(runtime["app"]) as client:
        yield client, runtime["repository"], runtime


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


def create(client, name, kind="CASH", currency="EUR"):
    response = client.post("/api/accounts", json={"name": name, "kind": kind, "currency": currency})
    assert response.status_code == 200
    return response.json()["id"]


def add(client, account, tipo, total, fecha="2026-03-05", currency=None):
    data = {"fecha": fecha, "tipo": tipo, "concepto": "Sintetico", "total": total}
    if currency is not None:
        data["currency"] = currency
    response = client.post(f"/api/movimiento/{account}", json=data)
    assert response.status_code == 200
    return response


def options(client, account):
    return client.get(f"/api/accounts/{account}/currency-options").json()


def test_preview_fija_y_conversion_muestra_origen(owner):
    client, _, _ = owner
    account = create(client, "Fija EUR")
    add(client, account, "Gasto", 10)
    assert options(client, account) == {
        "currency": "EUR", "revertTo": None, "blockedReason": None,
        "byCurrency": {
            "EUR": {"movementCount": 1, "holdingCount": 0, "balance": -10},
            "USD": {"movementCount": 0, "holdingCount": 0, "balance": 0.0},
        },
    }
    assert client.put(f"/api/accounts/{account}", json={"currency": "MIXED"}).json()["currency"] == "MIXED"
    preview = options(client, account)
    assert (preview["currency"], preview["revertTo"], preview["blockedReason"]) == ("MIXED", "EUR", None)
    assert preview["byCurrency"]["EUR"] == {"movementCount": 1, "holdingCount": 0, "balance": -10}
    summaries = {row["id"]: row for row in client.get("/api/accounts").json()}
    assert set(summaries[account]) == {"id", "name", "kind", "currency", "theme", "visiblePanels", "balances"}
    reverted = client.put(f"/api/accounts/{account}", json={"currency": "EUR", "theme": "slate"})
    assert reverted.json() == {"ok": True, "id": account, "theme": "slate", "currency": "EUR"}
    assert options(client, account)["currency"] == "EUR"
    assert {row["id"]: row for row in client.get("/api/accounts").json()}[account]["saldo"] == -10


def test_marca_persiste_tras_borrar_el_unico_movimiento_segunda(owner):
    client, repository, _ = owner
    account = create(client, "Fija EUR")
    assert client.put(f"/api/accounts/{account}", json={"currency": "MIXED"}).status_code == 200
    add(client, account, "Gasto", 5, currency="USD")
    preview = options(client, account)
    assert preview["revertTo"] is None and "irreversible" in preview["blockedReason"]
    assert repository.get_account(account).second_currency_used is True
    assert client.delete(f"/api/movimiento/{account}").status_code == 200
    assert repository.load(account) == []
    preview = options(client, account)
    assert preview["revertTo"] is None and "irreversible" in preview["blockedReason"]
    assert client.put(f"/api/accounts/{account}", json={"currency": "EUR"}).status_code == 400


def test_saldo_cero_en_segunda_no_hace_revertible(owner):
    client, _, _ = owner
    account = create(client, "Fija EUR")
    client.put(f"/api/accounts/{account}", json={"currency": "MIXED"})
    add(client, account, "Gasto", 5, currency="USD")
    add(client, account, "Devolución", 5, currency="USD")
    preview = options(client, account)
    assert preview["byCurrency"]["USD"] == {"movementCount": 2, "holdingCount": 0, "balance": 0}
    assert preview["revertTo"] is None


def test_mixta_de_nacimiento_bloqueada_con_motivo(owner):
    client, _, _ = owner
    account = create(client, "Mixta nacimiento", currency="MIXED")
    add(client, account, "Gasto", 10, currency="EUR")
    preview = options(client, account)
    assert preview["revertTo"] is None
    assert "origen" in preview["blockedReason"]
    assert client.put(f"/api/accounts/{account}", json={"currency": "EUR"}).status_code == 400
    assert client.put(f"/api/accounts/{account}", json={"currency": "USD"}).status_code == 400


def test_reversion_a_divisa_distinta_del_origen_rechazada(owner):
    client, _, _ = owner
    account = create(client, "Fija USD", currency="USD")
    client.put(f"/api/accounts/{account}", json={"currency": "MIXED"})
    assert options(client, account)["revertTo"] == "USD"
    assert client.put(f"/api/accounts/{account}", json={"currency": "EUR"}).status_code == 400
    assert client.put(f"/api/accounts/{account}", json={"currency": "USD"}).json()["currency"] == "USD"


def test_divisa_o_tema_invalidos_no_cambian_nada(owner):
    client, _, _ = owner
    account = create(client, "Fija EUR")
    assert client.put(f"/api/accounts/{account}", json={"currency": "MIXED", "theme": "no-existe"}).status_code == 400
    assert options(client, account)["currency"] == "EUR"
    assert {row["id"]: row for row in client.get("/api/accounts").json()}[account]["theme"] == "clay"
    assert client.put(f"/api/accounts/{account}", json={"currency": "GBP"}).status_code == 400
    assert client.put(f"/api/accounts/{account}", json={"currency": "USD"}).status_code == 400
    assert client.put(f"/api/accounts/{account}", json={"currency": "EUR", "theme": "no-existe"}).status_code == 400
    assert client.get(f"/api/accounts/{account}/currency-options").status_code == 200
    assert client.get("/api/accounts/no-existe/currency-options").status_code == 404


def test_transferencia_entrante_segunda_bloquea_reversion(owner):
    client, _, _ = owner
    origen = create(client, "Origen USD", currency="USD")
    destino = create(client, "Destino EUR")
    client.put(f"/api/accounts/{destino}", json={"currency": "MIXED"})
    response = client.post("/api/transferencia", json={
        "origen": origen, "destino": destino, "total": 10, "fecha": "2026-03-06",
        "destinationCurrency": "USD",
    })
    assert response.status_code == 200
    preview = options(client, destino)
    assert preview["byCurrency"]["USD"] == {"movementCount": 1, "holdingCount": 0, "balance": 10}
    assert preview["revertTo"] is None
    assert client.put(f"/api/accounts/{destino}", json={"currency": "EUR"}).status_code == 400


def test_presupuesto_segunda_insertado_sin_marcar_bloquea_por_revalidacion(owner):
    client, repository, _ = owner
    account = create(client, "Fija EUR")
    client.put(f"/api/accounts/{account}", json={"currency": "MIXED"})
    with repository._connect() as conn:
        conn.execute(
            "INSERT INTO cash_budgets (account_id, period_type, year, month, amount, currency) "
            "VALUES (?, 'month', 2026, 3, 100, 'USD')", (account,),
        )
    assert repository.get_account(account).second_currency_used is False
    preview = options(client, account)
    assert preview["revertTo"] is None and "presupuestos" in preview["blockedReason"]
    assert client.put(f"/api/accounts/{account}", json={"currency": "EUR"}).status_code == 400


def test_exportacion_pdf_no_supone_actividad(owner):
    client, repository, _ = owner
    account = create(client, "Fija EUR")
    client.put(f"/api/accounts/{account}", json={"currency": "MIXED"})
    with repository._connect() as conn:
        conn.execute(
            "INSERT INTO expense_export_settings (account_id, folder, first_month) VALUES (?, '/tmp', '2026-01')",
            (account,),
        )
        conn.execute(
            "INSERT INTO expense_exports (account_id, month, path, exported_at) VALUES (?, '2026-01', '/tmp/x.pdf', '2026-02-01')",
            (account,),
        )
    assert options(client, account)["revertTo"] == "EUR"


def test_holding_abierto_y_cerrado_en_segunda_bloquea_reversion(repository, ledger):
    account = CreateAccountUseCase(repository, ledger).execute(
        {"name": "Inv EUR", "kind": "INVESTMENT", "currency": "EUR"})
    add = AddMovementUseCase(repository, ledger)
    add.execute(account.id, {"tipo": "Ingreso", "concepto": "Fondos EUR", "total": 1000, "fecha": "2026-03-01"})
    UpdateAccountThemeUseCase(repository).execute(account.id, {"currency": "MIXED"})
    add.execute(account.id, {"tipo": "Ingreso", "concepto": "Fondos USD", "total": 100, "fecha": "2026-03-02", "currency": "USD"})
    holding = CreatePortfolioHoldingUseCase(repository, ledger).execute(account.id, {
        "portfolio": "Core", "ticker": "SYN", "shares": 2, "price": 10, "fecha": "2026-03-03", "currency": "USD",
    })
    preview = GetCurrencyOptionsUseCase(repository).execute(account.id)
    assert preview.by_currency["USD"].holding_count == 1
    assert preview.revert_to is None
    UpdatePortfolioHoldingUseCase(repository, ledger).execute(
        account.id, holding["id"], {"closePrice": 15, "fecha": "2026-03-04"})
    preview = GetCurrencyOptionsUseCase(repository).execute(account.id)
    assert preview.by_currency["USD"].holding_count == 1
    assert preview.revert_to is None
    with pytest.raises(Exception):
        UpdateAccountThemeUseCase(repository).execute(account.id, {"currency": "EUR"})


def test_migracion_repite_sobre_bases_sin_columnas(repository):
    with repository._connect() as conn:
        conn.execute("INSERT INTO accounts (id, name, kind, currency) VALUES ('legacy', 'Legacy', 'CASH', 'MIXED')")
        conn.execute("ALTER TABLE accounts DROP COLUMN currency_origin")
        conn.execute("ALTER TABLE accounts DROP COLUMN second_currency_used")
    reopened = SQLiteMovementRepository(repository.db_path)
    again = SQLiteMovementRepository(repository.db_path)
    account = again.get_account("legacy")
    assert (account.currency, account.currency_origin, account.second_currency_used) == ("MIXED", None, False)
    preview = GetCurrencyOptionsUseCase(reopened).execute("legacy")
    assert preview.revert_to is None and "origen" in preview.blocked_reason
    assert reopened.get_account("legacy").currency == "MIXED"


def test_dos_reversiones_concurrentes_dejan_la_cuenta_fija(owner):
    _, _, runtime = owner
    account = create(TestClient(runtime["app"]), "Fija EUR")
    TestClient(runtime["app"]).put(f"/api/accounts/{account}", json={"currency": "MIXED"})
    results = []

    def revert():
        response = TestClient(runtime["app"]).put(f"/api/accounts/{account}", json={"currency": "EUR"})
        results.append(response.status_code)

    threads = [threading.Thread(target=revert) for _ in range(2)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    assert sorted(results) == [200, 200]
    assert runtime["repository"].get_account(account).currency == "EUR"
