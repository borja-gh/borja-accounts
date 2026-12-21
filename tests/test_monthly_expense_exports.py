import os
import runpy
import sqlite3
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from pypdf import PdfReader

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from infrastructure.persistence.sqlite.expense_exports import SQLiteExpenseExportStore

from test_movement_reclassification import add, create_account

APP_PATH = Path(__file__).resolve().parents[1] / "app/main.py"


@pytest.fixture
def owner(tmp_path, monkeypatch):
    with monkeypatch.context() as environment:
        environment.setenv("TZ", "Europe/Madrid")
        time.tzset()
        environment.setenv("BORJA_ACCOUNTS_DB", str(tmp_path / "accounts.db"))
        environment.setenv("BORJA_ACCOUNTS_REFERENCE_NOW", "2026-11-30T22:59:59+00:00")
        app = runpy.run_path(str(APP_PATH))["app"]
        with TestClient(app, raise_server_exceptions=False) as client:
            yield client, environment
    time.tzset()


def export_path(account):
    return f"/api/accounts/{account}/expense-exports"


def configure(client, account, folder):
    return client.put(export_path(account), json={"folder": str(folder)})


def export(client, account, month):
    return client.post(export_path(account), json={"month": month})


def pdf_text(file):
    return " ".join(" ".join(page.extract_text().split()) for page in PdfReader(file).pages)


def test_last_closed_month_backlog_gaps_history_and_integration_isolation(owner, tmp_path):
    client, environment = owner
    cash = create_account(client, "Cash")
    investment = create_account(client, "Investment", "INVESTMENT")
    assert add(client, cash, "Gasto", "Anterior al seguimiento", 9, fecha="2021-06-03").status_code == 200
    assert client.get(export_path(cash)).json() == {"folder": None, "pending": [], "history": [], "firstMonth": None}
    assert configure(client, cash, "relative").status_code == 400
    assert configure(client, cash, tmp_path / "missing").status_code == 400
    assert configure(client, investment, tmp_path).status_code == 400
    assert client.get(export_path("missing")).status_code == 404
    assert export(client, cash, "2026-10").status_code == 400
    status = configure(client, cash, tmp_path)
    assert status.json()["firstMonth"] == "2026-10"
    assert status.json()["pending"] == ["2026-10"]
    assert export(client, cash, "2026-11").status_code == 400
    assert export(client, cash, "2026-09").status_code == 400
    for bad in ["2026-13", "2026-1", "../../secreto"]:
        assert export(client, cash, bad).status_code == 400

    environment.setenv("BORJA_ACCOUNTS_REFERENCE_NOW", "2026-11-30T23:00:00+00:00")
    assert client.get(export_path(cash)).json()["pending"] == ["2026-11", "2026-10"]
    generated = export(client, cash, "2026-11")
    assert generated.status_code == 200, generated.text
    status = generated.json()
    assert status["pending"] == ["2026-10"]
    november = Path(status["history"][0]["path"])
    assert "Total neto 0,00 0,00 0,00" in pdf_text(november)

    environment.setenv("BORJA_ACCOUNTS_REFERENCE_NOW", "2027-02-01T10:00:00+00:00")
    moved = tmp_path / "Carpeta nueva"
    moved.mkdir()
    status = configure(client, cash, moved).json()
    assert status["firstMonth"] == "2026-10"
    assert status["pending"] == ["2027-01", "2026-12", "2026-10"]
    october = export(client, cash, "2026-10").json()
    assert october["history"][0]["path"] == str(november)
    assert Path(october["history"][1]["path"]).parent == moved
    assert october["pending"] == ["2027-01", "2026-12"]

    restarted = runpy.run_path(str(APP_PATH))["app"]
    with TestClient(restarted) as new_client:
        assert new_client.get(export_path(cash)).json() == october
        spec = new_client.get("/api/v1/openapi.json").json()["paths"]
        assert not any("expense-exports" in path for path in spec)
        assert new_client.get("/api/v1" + export_path(cash).removeprefix("/api")).status_code == 404
        assert new_client.delete(f"/api/accounts/{cash}").status_code == 200
        assert new_client.get(export_path(cash)).status_code == 404
    assert november.is_file()


@pytest.mark.parametrize("currency", ["EUR", "USD"])
def test_pdf_signed_monthly_comparison_with_native_currency_and_subconcepts(owner, tmp_path, currency):
    client, _ = owner
    account = create_account(client, "¿Coche & café?", currency=currency)
    for tipo, concepto, total, subconcepto, fecha in (
        ("Gasto", "Coche", 100, "Taller", "2026-09-10"),
        ("Gasto", "Solo anterior", 10, None, "2026-09-10"),
        ("Gasto", "Muy antiguo", 999, None, "2026-08-31"),
        ("Devolución", "Coche", 160, "Taller", "2026-10-10"),
        ("Devolución", "Coche", 5, None, "2026-10-31T23:59:59.999999"),
        ("Gasto", "Fuera del cierre", 777, None, "2026-11-01T00:00:00"),
        ("Ingreso", "Excluido", 40, None, "2026-10-20"),
    ):
        assert add(client, account, tipo, concepto, total, subconcepto, fecha).status_code == 200
    assert configure(client, account, tmp_path).status_code == 200
    response = export(client, account, "2026-10")
    assert response.status_code == 200, response.text
    path = Path(response.json()["history"][0]["path"])
    contents = pdf_text(path)
    assert f"¿Coche & café? · 2026-10 {currency}" in contents
    assert "2026-10 2026-09 Diferencia Total neto -165,00 110,00 -275,00" in contents
    assert "Taller -160,00 100,00 -260,00" in contents
    assert "Sin subconcepto -5,00 0,00 -5,00" in contents
    assert "Solo anterior 0,00 10,00 -10,00" in contents
    assert not any(label in contents for label in ["Media", "Muy antiguo", "Fuera del cierre", "Excluido"])
    assert path.parent == tmp_path.resolve()


def test_mixed_pdf_partitions_both_months_and_persists_one_export(owner, tmp_path):
    client, environment = owner
    account = create_account(client, "Caja mixta", currency="MIXED")
    for currency, tipo, amount, detail, date in (
        ("EUR", "Gasto", 40, "Taller EUR", "2026-09-10"),
        ("EUR", "Gasto", 110, "Taller EUR", "2026-10-10"),
        ("EUR", "Devolución", 10, "Taller EUR", "2026-10-15"),
        ("USD", "Gasto", 25, "Taller USD", "2026-09-28"),
        ("USD", "Devolución", 7, "Seguro USD", "2026-11-05"),
        ("USD", "Ingreso", 300, "Fuera del informe", "2026-10-10"),
    ):
        assert add(client, account, tipo, "Coche", amount, detail, date, currency=currency).status_code == 200
    assert configure(client, account, tmp_path).json()["pending"] == ["2026-10"]
    environment.setenv("BORJA_ACCOUNTS_REFERENCE_NOW", "2026-12-01T10:00:00+00:00")
    assert client.get(export_path(account)).json()["pending"] == ["2026-11", "2026-10"]

    october = export(client, account, "2026-10").json()
    october_file, = tmp_path.glob("*.pdf")
    assert october["pending"] == ["2026-11"]
    assert len(october["history"]) == 1
    assert october["history"][0]["path"] == str(october_file)
    eur, usd = pdf_text(october_file).split(" USD Concepto / subconcepto ")
    assert "EUR Concepto / subconcepto 2026-10 2026-09 Diferencia Total neto 100,00 40,00 +60,00" in eur
    assert "Taller EUR 100,00 40,00 +60,00" in eur
    assert "2026-10 2026-09 Diferencia Total neto 0,00 25,00 -25,00" in usd
    assert "Taller USD 0,00 25,00 -25,00" in usd
    assert "Taller USD" not in eur and "Taller EUR" not in usd
    assert "Fuera del informe" not in usd
    original_bytes = october_file.read_bytes()

    with TestClient(runpy.run_path(str(APP_PATH))["app"]) as restarted:
        assert restarted.get(export_path(account)).json() == october
        assert export(restarted, account, "2026-10").json() == october
        assert list(tmp_path.glob("*.pdf")) == [october_file]
        assert october_file.read_bytes() == original_bytes
        november = export(restarted, account, "2026-11").json()
    assert november["pending"] == []
    assert len(november["history"]) == 2
    november_file = Path(november["history"][0]["path"])
    assert set(tmp_path.glob("*.pdf")) == {october_file, november_file}
    eur, usd = pdf_text(november_file).split(" USD Concepto / subconcepto ")
    assert "EUR Concepto / subconcepto 2026-11 2026-10 Diferencia Total neto 0,00 100,00 -100,00" in eur
    assert "2026-11 2026-10 Diferencia Total neto -7,00 0,00 -7,00" in usd
    assert "Seguro USD -7,00 0,00 -7,00" in usd


def test_converting_to_mixed_preserves_fixed_pdf_history(owner, tmp_path):
    client, environment = owner
    account = create_account(client, "Caja USD", currency="USD")
    assert add(client, account, "Gasto", "Coche", 25, fecha="2026-10-10").status_code == 200
    assert configure(client, account, tmp_path).status_code == 200
    fixed = export(client, account, "2026-10").json()
    pdf, = tmp_path.glob("*.pdf")
    original_bytes = pdf.read_bytes()
    assert client.put(f"/api/accounts/{account}", json={"currency": "MIXED"}).status_code == 200
    assert client.get(export_path(account)).json() == fixed
    assert export(client, account, "2026-10").json() == fixed
    assert pdf.read_bytes() == original_bytes

    environment.setenv("BORJA_ACCOUNTS_REFERENCE_NOW", "2026-12-01T10:00:00+00:00")
    mixed = export(client, account, "2026-11").json()
    assert mixed["history"][1] == fixed["history"][0]
    contents = pdf_text(mixed["history"][0]["path"])
    assert "EUR Concepto / subconcepto 2026-11 2026-10 Diferencia Total neto 0,00 0,00 0,00" in contents
    assert "USD Concepto / subconcepto 2026-11 2026-10 Diferencia Total neto 0,00 25,00 -25,00" in contents


def test_collision_concurrent_retries_and_paused_commit_keep_one_pdf(owner, tmp_path, monkeypatch):
    client, _ = owner
    cash = create_account(client, "Cash")
    assert configure(client, cash, tmp_path).status_code == 200
    original_complete = SQLiteExpenseExportStore.complete

    def failed_commit(*args):
        raise sqlite3.OperationalError("synthetic commit failure")

    monkeypatch.setattr(SQLiteExpenseExportStore, "complete", failed_commit)
    assert export(client, cash, "2026-10").status_code == 500
    pdf, = tmp_path.glob("*.pdf")
    original_bytes = pdf.read_bytes()
    assert client.get(export_path(cash)).json()["pending"] == ["2026-10"]
    monkeypatch.setattr(SQLiteExpenseExportStore, "complete", original_complete)

    reconfigured = tmp_path / "Other folder"
    reconfigured.mkdir()
    assert configure(client, cash, reconfigured).status_code == 200
    gate = Barrier(2)

    def retry():
        gate.wait()
        return export(client, cash, "2026-10")

    with ThreadPoolExecutor(2) as pool:
        responses = [pool.submit(retry) for _ in range(2)]
        assert all(result.result().status_code == 200 for result in responses)
    assert pdf.read_bytes() == original_bytes
    assert list(reconfigured.iterdir()) == []
    assert len(client.get(export_path(cash)).json()["history"]) == 1

    monkeypatch.setenv("BORJA_ACCOUNTS_REFERENCE_NOW", "2026-12-01T09:00:00+00:00")
    next_pdf = reconfigured / pdf.name.replace("2026-10", "2026-11")
    next_pdf.write_bytes(b"foreign PDF")
    assert export(client, cash, "2026-11").status_code == 409
    assert next_pdf.read_bytes() == b"foreign PDF"
    assert client.get(export_path(cash)).json()["pending"] == ["2026-11"]
    assert configure(client, cash, tmp_path).status_code == 200
    other_target = tmp_path / next_pdf.name
    other_target.symlink_to(next_pdf)
    assert export(client, cash, "2026-11").status_code == 409
    assert other_target.is_symlink() and next_pdf.read_bytes() == b"foreign PDF"


def test_pdf_write_error_keeps_month_pending_and_retry_uses_latest_expenses(owner, tmp_path, monkeypatch):
    client, _ = owner
    cash = create_account(client, "Cash")
    assert configure(client, cash, tmp_path).status_code == 200
    with monkeypatch.context() as filesystem:
        def link_failure(*args, **kwargs):
            raise OSError("synthetic disk failure")

        filesystem.setattr(os, "link", link_failure)
        assert export(client, cash, "2026-10").status_code == 400
        assert client.get(export_path(cash)).json()["history"] == []
        assert client.get(export_path(cash)).json()["pending"] == ["2026-10"]
        assert not list(tmp_path.glob("*.pdf"))
        assert not list(tmp_path.glob(".gastos-*.tmp"))
    assert add(client, cash, "Gasto", "Registro tardío", 12, fecha="2026-10-10").status_code == 200
    response = export(client, cash, "2026-10")
    assert response.status_code == 200, response.text
    assert "Registro tardío 12,00 0,00 +12,00" in pdf_text(response.json()["history"][0]["path"])
