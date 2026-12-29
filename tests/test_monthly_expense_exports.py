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


def csv_rows(file):
    import csv as csv_module
    with open(file, encoding="utf-8-sig", newline="") as handle:
        return list(csv_module.DictReader(handle, delimiter=";"))


def pdf_files(root):
    return sorted(root.rglob("*.pdf"))


def csv_files(root):
    return sorted(root.rglob("*.csv"))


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
    assert november.parent == tmp_path.resolve() / "11-26"
    assert november.name == "11-26-Cash.pdf"
    assert status["history"][0]["csvPath"] == str(november.parent / "detalle-Cash.csv")
    assert Path(status["history"][0]["csvPath"]).is_file()
    assert "Sin apuntes en este mes." in pdf_text(november)
    assert len(csv_rows(status["history"][0]["csvPath"])) == 0

    environment.setenv("BORJA_ACCOUNTS_REFERENCE_NOW", "2027-02-01T10:00:00+00:00")
    moved = tmp_path / "Carpeta nueva"
    moved.mkdir()
    status = configure(client, cash, moved).json()
    assert status["firstMonth"] == "2026-10"
    assert status["pending"] == ["2027-01", "2026-12", "2026-10"]
    october = export(client, cash, "2026-10").json()
    assert october["history"][0]["path"] == str(november)
    assert Path(october["history"][1]["path"]).parent == moved / "10-26"
    assert Path(october["history"][1]["path"]).name == "10-26-Cash.pdf"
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
    assert "Resumen económico" in contents and "Extracto de apuntes" not in contents
    assert "Ingreso +40,00 0,00 +40,00" in contents
    assert "Gasto 0,00 -110,00 +110,00" in contents
    assert "Taller +160,00 0,00 +160,00" in contents
    assert "Taller 0,00 -100,00 +100,00" in contents
    assert "Sin subconcepto +5,00 0,00 +5,00" in contents
    assert "Solo anterior 0,00 -10,00 +10,00" in contents
    assert "Extracto de apuntes" not in contents
    assert "Evolución de 6 meses" not in contents
    assert not any(label in contents for label in ["Media", "Muy antiguo", "Fuera del cierre"])
    assert path.parent == tmp_path.resolve() / "10-26"
    assert path.name == "10-26-¿Coche & café.pdf"
    rows = csv_rows(response.json()["history"][0]["csvPath"])
    assert Path(response.json()["history"][0]["csvPath"]).name == "detalle-¿Coche & café.csv"
    assert rows[-1] == {
        "Cuenta": account, "Fecha": "2026-10-31 23:59:59.999999", "Moneda": currency,
        "Tipo": "Devolución", "Tipo original": "Devolución", "Concepto": "Coche",
        "Subconcepto": "", "Importe": "+5", "Saldo": "-904", "ID": rows[-1]["ID"],
        "TransferLinkId": "", "ExchangeRate": "",
    }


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
    october_file, = pdf_files(tmp_path)
    assert october["pending"] == ["2026-11"]
    assert len(october["history"]) == 1
    assert october["history"][0]["path"] == str(october_file)
    eur, usd = pdf_text(october_file).split(" USD Resumen económico", 1)
    assert "Extracto de apuntes" not in eur + usd
    october_csv, = csv_files(tmp_path)
    assert october_csv.parent == tmp_path / "10-26"
    assert october_csv.name == "detalle-Caja mixta.csv"
    assert [(row["Moneda"], row["Fecha"][:10], row["Importe"]) for row in csv_rows(october_csv)] == [
        ("EUR", "2026-10-10", "-110"), ("USD", "2026-10-10", "+300"), ("EUR", "2026-10-15", "+10"),
    ]
    assert "Gasto -110,00 -40,00 -70,00" in eur
    assert "Taller EUR -110,00 -40,00 -70,00" in eur
    assert "Ingreso +300,00 0,00 +300,00" in usd
    assert "Gasto 0,00 -25,00 +25,00" in usd
    assert "Taller USD 0,00 -25,00 +25,00" in usd
    assert "Taller USD" not in eur and "Taller EUR" not in usd
    original_bytes = october_file.read_bytes()

    with TestClient(runpy.run_path(str(APP_PATH))["app"]) as restarted:
        assert restarted.get(export_path(account)).json() == october
        assert export(restarted, account, "2026-10").json() == october
        assert pdf_files(tmp_path) == [october_file]
        assert october_file.read_bytes() == original_bytes
        november = export(restarted, account, "2026-11").json()
    assert november["pending"] == []
    assert len(november["history"]) == 2
    november_file = Path(november["history"][0]["path"])
    assert set(pdf_files(tmp_path)) == {october_file, november_file}
    assert len(csv_files(tmp_path)) == 2
    eur, usd = pdf_text(november_file).split(" USD Resumen económico", 1)
    assert "Gasto 0,00 -110,00 +110,00" in eur
    assert "Devolución +7,00 0,00 +7,00" in usd
    assert "Seguro USD +7,00 0,00 +7,00" in usd


def test_converting_to_mixed_preserves_fixed_pdf_history(owner, tmp_path):
    client, environment = owner
    account = create_account(client, "Caja USD", currency="USD")
    assert add(client, account, "Gasto", "Coche", 25, fecha="2026-10-10").status_code == 200
    assert configure(client, account, tmp_path).status_code == 200
    fixed = export(client, account, "2026-10").json()
    pdf, = pdf_files(tmp_path)
    original_bytes = pdf.read_bytes()
    assert client.put(f"/api/accounts/{account}", json={"currency": "MIXED"}).status_code == 200
    assert client.get(export_path(account)).json() == fixed
    assert export(client, account, "2026-10").json() == fixed
    assert pdf.read_bytes() == original_bytes

    environment.setenv("BORJA_ACCOUNTS_REFERENCE_NOW", "2026-12-01T10:00:00+00:00")
    mixed = export(client, account, "2026-11").json()
    assert mixed["history"][1] == fixed["history"][0]
    contents = pdf_text(mixed["history"][0]["path"])
    assert "EUR Resumen económico 2026-11 2026-10 Diferencia Ingresos ordinarios 0,00 0,00 0,00" in contents
    assert "USD Resumen económico 2026-11 2026-10 Diferencia Ingresos ordinarios 0,00 0,00 0,00" in contents
    assert "Gasto 0,00 -25,00 +25,00" in contents


def test_collision_concurrent_retries_and_paused_commit_keep_one_pdf(owner, tmp_path, monkeypatch):
    client, _ = owner
    cash = create_account(client, "Cash")
    assert configure(client, cash, tmp_path).status_code == 200
    original_complete = SQLiteExpenseExportStore.complete

    def failed_commit(*args):
        raise sqlite3.OperationalError("synthetic commit failure")

    monkeypatch.setattr(SQLiteExpenseExportStore, "complete", failed_commit)
    assert export(client, cash, "2026-10").status_code == 500
    pdf, = pdf_files(tmp_path)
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
    next_pdf = reconfigured / "11-26" / "11-26-Cash.pdf"
    next_pdf.parent.mkdir(parents=True)
    next_pdf.write_bytes(b"foreign PDF")
    assert export(client, cash, "2026-11").status_code == 409
    assert next_pdf.read_bytes() == b"foreign PDF"
    assert client.get(export_path(cash)).json()["pending"] == ["2026-11"]
    assert configure(client, cash, tmp_path).status_code == 200
    other_target = tmp_path / "11-26" / next_pdf.name
    other_target.parent.mkdir(parents=True, exist_ok=True)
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
        assert not pdf_files(tmp_path)
        assert not list(tmp_path.rglob(".gastos-*.tmp"))
    assert add(client, cash, "Gasto", "Registro tardío", 12, fecha="2026-10-10").status_code == 200
    response = export(client, cash, "2026-10")
    assert response.status_code == 200, response.text
    assert "Registro tardío -12,00 0,00 -12,00" in pdf_text(response.json()["history"][0]["path"])


def regenerate(client, account, month):
    return client.post(export_path(account), json={"month": month, "regenerate": True})


def test_extract_summary_by_type_and_balances(owner, tmp_path):
    client, _ = owner
    account = create_account(client, "Informe sintético")
    assert add(client, account, "Ingreso", "Apertura", 1000, fecha="2026-09-01").status_code == 200
    assert add(client, account, "Nómina", "Sueldo", 2000, fecha="2026-10-05").status_code == 200
    assert add(client, account, "Gasto", "Coche", 120, "Taller", "2026-10-06").status_code == 200
    assert add(client, account, "Devolución", "Coche", 170, "Taller", "2026-10-07").status_code == 200
    assert add(client, account, "Ingreso", "Extra", 50, fecha="2026-09-15").status_code == 200
    assert configure(client, account, tmp_path).status_code == 200
    response = export(client, account, "2026-10")
    assert response.status_code == 200, response.text
    path = Path(response.json()["history"][0]["path"])
    text = pdf_text(path)
    assert response.json()["history"][0]["version"] == 1
    assert "Resumen económico" in text and "Extracto de apuntes" not in text
    assert "Evolución de 6 meses" not in text and "Ranking de conceptos" not in text
    assert "Ingresos ordinarios 2.000,00 1.050,00 +950,00" in text
    assert "Gastos brutos 120,00 0,00 +120,00" in text
    assert "Devoluciones 170,00 0,00 +170,00" in text
    assert "Gastos netos -50,00 0,00 -50,00" in text
    assert "Balance 2.050,00 1.050,00 +1.000,00" in text
    assert "Nómina +2.000,00 0,00 +2.000,00" in text
    assert "Gasto -120,00 0,00 -120,00" in text
    assert "Devolución +170,00 0,00 +170,00" in text
    assert "Saldo inicial 1.050,00" in text and "Resultado económico +2.050,00" in text
    assert "Saldo final 3.100,00" in text
    assert "Variación de saldo +2.050,00" in text
    assert "Comprobación (extracto − variación) 0,00" in text
    assert "2026-10-07 00:00:00.000000" not in text
    rows = csv_rows(response.json()["history"][0]["csvPath"])
    assert rows[-1]["Fecha"] == "2026-10-07 00:00:00.000000"
    assert rows[-1]["Importe"] == "+170" and rows[-1]["Saldo"] == "3100"
    assert len(PdfReader(path).pages) >= 1


def test_regenerate_preserves_previous_pdf_and_lists_versions(owner, tmp_path):
    client, _ = owner
    account = create_account(client, "Regenerable")
    assert add(client, account, "Gasto", "Coche", 10, fecha="2026-10-10").status_code == 200
    assert configure(client, account, tmp_path).status_code == 200
    first = export(client, account, "2026-10").json()
    first_pdf = Path(first["history"][0]["path"])
    first_bytes = first_pdf.read_bytes()
    assert add(client, account, "Gasto", "Coche", 5, fecha="2026-10-11").status_code == 200
    assert export(client, account, "2026-10").json() == first
    second = regenerate(client, account, "2026-10").json()
    assert second["pending"] == []
    assert [item["version"] for item in second["history"]] == [2, 1]
    second_pdf = Path(second["history"][0]["path"])
    assert second_pdf.name == "10-26-Regenerable-v2.pdf"
    assert second_pdf.parent == first_pdf.parent == tmp_path / "10-26"
    assert first_pdf.read_bytes() == first_bytes and "Coche -15,00 0,00 -15,00" in pdf_text(second_pdf)
    assert len(pdf_files(tmp_path)) == 2 and len(csv_files(tmp_path)) == 2
    second_csv = Path(second["history"][0]["csvPath"])
    assert second_csv.name == "detalle-Regenerable-v2.csv"
    assert Path(first["history"][0]["csvPath"]).read_bytes() != second_csv.read_bytes()


def test_export_paths_use_visible_name_without_traversal(owner, tmp_path):
    client, _ = owner
    account = create_account(client, "../Secreto\\José?")
    assert configure(client, account, tmp_path).status_code == 200
    response = export(client, account, "2026-10")
    assert response.status_code == 200, response.text
    history = response.json()["history"][0]
    pdf = Path(history["path"])
    assert pdf.parent == tmp_path / "10-26"
    assert pdf.name == "10-26-Secreto-José.pdf"
    assert Path(history["csvPath"]).name == "detalle-Secreto-José.csv"
    assert not list(tmp_path.glob("Secreto*"))


def test_colliding_visible_names_do_not_overwrite_other_account(owner, tmp_path):
    client, _ = owner
    first = create_account(client, "Banco/Principal")
    second = create_account(client, "Banco-Principal")
    assert configure(client, first, tmp_path).status_code == 200
    assert configure(client, second, tmp_path).status_code == 200
    exported = export(client, first, "2026-10")
    assert exported.status_code == 200, exported.text
    pdf = Path(exported.json()["history"][0]["path"])
    assert pdf.name == "10-26-Banco-Principal.pdf"
    original_bytes = pdf.read_bytes()
    assert export(client, second, "2026-10").status_code == 409
    assert pdf.read_bytes() == original_bytes
    assert client.get(export_path(second)).json()["history"] == []
    assert client.get(export_path(second)).json()["pending"] == ["2026-10"]


@pytest.mark.parametrize("name,expected", [
    (" Banco ", "Banco"),
    ("../..\\Secreto..", "Secreto"),
    ("/", "Cuenta"),
    ("   ", "Cuenta"),
    ('A/B\\C:D*E?F"G<H>I|J', "A-B-C-D-E-F-G-H-I-J"),
    ("José & María", "José & María"),
    ("a\x01b", "a-b"),
])
def test_visible_name_sanitizes_separators_and_preserves_case_and_accents(name, expected):
    from application.use_cases.monthly_expense_exports import MonthlyExpenseExports
    assert MonthlyExpenseExports._visible_name(name) == expected


def test_visible_name_caps_utf8_bytes():
    from application.use_cases.monthly_expense_exports import MonthlyExpenseExports
    assert len(MonthlyExpenseExports._visible_name("á" * 100).encode("utf-8")) <= 120


def test_long_labels_paginate_detail_without_truncating_values(owner, tmp_path):
    client, _ = owner
    account = create_account(client, "Largos")
    long_name = "Concepto " + "muy largo " * 12
    for index in range(80):
        assert add(client, account, "Gasto", long_name, index + 1, f"Subconcepto {index}", "2026-10-10").status_code == 200
    assert configure(client, account, tmp_path).status_code == 200
    response = export(client, account, "2026-10")
    assert response.status_code == 200, response.text
    path = Path(response.json()["history"][0]["path"])
    pages = PdfReader(path).pages
    assert len(pages) > 2
    assert "Gasto -3.240,00 0,00 -3.240,00" in pdf_text(path)
    assert sum("Concepto / subconcepto" in page.extract_text() for page in pages) > 1


def test_empty_month_keeps_prior_balance_in_reconciliation(owner, tmp_path):
    client, _ = owner
    account = create_account(client, "Sin actividad")
    assert add(client, account, "Ingreso", "Apertura", 400, fecha="2026-09-10").status_code == 200
    assert configure(client, account, tmp_path).status_code == 200
    response = export(client, account, "2026-10")
    assert response.status_code == 200, response.text
    text = pdf_text(Path(response.json()["history"][0]["path"]))
    assert "Saldo inicial 400,00" in text and "Saldo final 400,00" in text
    assert "Otros movimientos 0,00" in text


def test_mixed_inactive_currency_keeps_zero_reconciliation(owner, tmp_path):
    client, _ = owner
    account = create_account(client, "Mixta inactiva", currency="MIXED")
    assert add(client, account, "Ingreso", "Apertura EUR", 250, fecha="2026-09-10", currency="EUR").status_code == 200
    assert configure(client, account, tmp_path).status_code == 200
    response = export(client, account, "2026-10")
    assert response.status_code == 200, response.text
    text = pdf_text(Path(response.json()["history"][0]["path"]))
    usd = text.split("USD Resumen económico", 1)[1]
    assert "Saldo inicial 0,00" in usd and "Saldo final 0,00" in usd
    assert "Otros movimientos 0,00" in usd


def test_extract_by_type_includes_refund_and_transfer_out_subtracts(owner, tmp_path):
    client, _ = owner
    account = create_account(client, "Extracto sintético")
    other = create_account(client, "Destino sintético")
    assert add(client, account, "Ingreso", "Apertura", 1000, fecha="2026-09-01").status_code == 200
    assert add(client, account, "Gasto", "Solo anterior", 99, fecha="2026-09-10").status_code == 200
    assert add(client, account, "Nómina", "Sueldo", 3000, fecha="2026-10-05").status_code == 200
    for index in range(1, 13):
        assert add(client, account, "Gasto", f"Concepto {index:02d}", index * 10, fecha="2026-10-10").status_code == 200
    long_refund = "Devolución de la compra de material de oficina y suministros del trimestre"
    assert add(client, account, "Devolución", long_refund, 500, fecha="2026-10-11").status_code == 200
    assert add(client, account, "Devolución", "Pequeño", 5, fecha="2026-10-12").status_code == 200
    transfer = client.post("/api/transferencia", json={
        "origen": account, "destino": other, "total": 40, "fecha": "2026-10-15T12:00:00",
    })
    assert transfer.status_code == 200
    assert configure(client, account, tmp_path).status_code == 200
    response = export(client, account, "2026-10")
    assert response.status_code == 200, response.text
    text = pdf_text(Path(response.json()["history"][0]["path"]))
    assert len(PdfReader(Path(response.json()["history"][0]["path"])).pages) >= 2
    assert "Devolución +505,00 0,00 +505,00" in text
    assert "Concepto 12 -120,00 0,00 -120,00" in text
    assert long_refund in text
    assert "Solo anterior 0,00 -99,00 +99,00" in text
    assert "Transferencia saliente -40,00 0,00 -40,00" in text
    assert "Transferencias salientes -40,00" in text
    assert "Otros movimientos 0,00" in text and "Saldo final 3.586,00" in text
    assert "Gastos netos 275,00" in text
    assert "Ranking de conceptos" not in text and "Evolución de 6 meses" not in text


def test_report_matches_kpis_with_unlinked_outflow_partial_refund_and_linked_transfer(owner, tmp_path):
    client, environment = owner
    account = create_account(client, "Cotejo sintético", currency="MIXED")
    other = create_account(client, "Destino EUR", currency="EUR")
    assert add(client, account, "Ingreso", "Apertura", 1000, fecha="2026-09-01", currency="EUR").status_code == 200
    assert add(client, account, "Nómina", "Sueldo", 2000, fecha="2026-10-05", currency="EUR").status_code == 200
    assert add(client, account, "Gasto", "Coche", 100.10, "Taller", "2026-10-06", currency="EUR").status_code == 200
    assert add(client, account, "Devolución", "Coche", 40.20, "Taller", "2026-10-07", currency="EUR").status_code == 200
    assert add(client, account, "Transferencia", "Salida sin enlace", 25, fecha="2026-10-08", currency="EUR").status_code == 200
    assert add(client, account, "Gasto", "Comida", 12.34, fecha="2026-10-10", currency="EUR").status_code == 200
    transfer = client.post("/api/transferencia", json={
        "origen": account, "destino": other, "total": 60, "fecha": "2026-10-09T12:00:00",
        "originCurrency": "EUR", "destinationCurrency": "EUR",
    })
    assert transfer.status_code == 200, transfer.text
    assert configure(client, account, tmp_path).status_code == 200
    response = export(client, account, "2026-10")
    assert response.status_code == 200, response.text
    text = pdf_text(Path(response.json()["history"][0]["path"]))
    assert "Ingresos ordinarios 2.000,00 1.000,00 +1.000,00" in text
    assert "Gastos brutos 137,44 0,00 +137,44" in text
    assert "Devoluciones 40,20 0,00 +40,20" in text
    assert "Gastos netos 97,24 0,00 +97,24" in text
    assert "Balance 1.902,76 1.000,00 +902,76" in text
    assert "Saldo inicial 1.000,00" in text and "Saldo final 2.842,76" in text
    assert "Transferencias salientes -60,00" in text and "Otros movimientos 0,00" in text
    assert "Taller -100,10 0,00 -100,10" in text and "Taller +40,20 0,00 +40,20" in text
    assert "Salida sin enlace -25,00 0,00 -25,00" in text
    assert "Gasto -137,44 0,00 -137,44" in text
    usd = text.split("USD Resumen económico", 1)[1]
    assert "Sin apuntes en este mes." in usd
    environment.setenv("BORJA_ACCOUNTS_REFERENCE_NOW", "2026-10-15T12:00:00+00:00")
    kpis = client.get(f"/api/accounts/{account}/kpis?period=mes&currency=EUR").json()
    assert kpis["saldo"] == 2842.76
    assert kpis["ingresos"] == 2000.0 and kpis["gastosBrutos"] == 137.44
    assert kpis["devoluciones"] == 40.2 and kpis["gastos"] == 97.24
    assert kpis["balance"] == 1902.76


def test_extract_includes_aperture_bets_and_linked_incoming_once(owner, tmp_path):
    client, _ = owner
    account = create_account(client, "Completo")
    other = create_account(client, "Origen")
    assert add(client, account, "Ingreso", "Sueldo", 1000, fecha="2026-10-01").status_code == 200
    assert add(client, account, "Apuestas", "Liga", 100, fecha="2026-10-05").status_code == 200
    assert add(client, account, "Apuestas_r", "Liga", 130, fecha="2026-10-20").status_code == 200
    assert add(client, account, "Transferencia", "A cuenta externa", 20, fecha="2026-10-11").status_code == 200
    transfer = client.post("/api/transferencia", json={
        "origen": other, "destino": account, "total": 40, "fecha": "2026-10-10T12:00:00",
    })
    assert transfer.status_code == 200, transfer.text
    assert configure(client, account, tmp_path).status_code == 200
    response = export(client, account, "2026-10")
    assert response.status_code == 200, response.text
    text = pdf_text(Path(response.json()["history"][0]["path"]))
    assert "Apuesta -100,00 0,00 -100,00" in text
    assert "Liquidación de apuesta +130,00 0,00 +130,00" in text
    assert "Transferencia entrante +40,00 0,00 +40,00" in text
    assert "A cuenta externa -20,00 0,00 -20,00" in text
    assert "Resultado económico +980,00" in text
    assert "Otros movimientos +30,00" in text
    assert "Saldo final 1.050,00" in text
    assert "Comprobación (extracto − variación) 0,00" in text
    assert "Vínculo " not in text
    csv_entry = next(row for row in csv_rows(response.json()["history"][0]["csvPath"]) if row["Tipo"] == "Transferencia entrante")
    assert csv_entry["TransferLinkId"] and len(csv_entry["TransferLinkId"]) == 36


def test_extract_shows_link_and_fx_for_cross_currency_transfer(owner, tmp_path):
    client, _ = owner
    mixed = create_account(client, "FX sintética", currency="MIXED")
    fixed = create_account(client, "Origen FX", currency="EUR")
    transfer = client.post("/api/transferencia", json={
        "origen": fixed, "destino": mixed, "destinationCurrency": "USD", "total": 12,
        "exchangeRate": 1.25, "fecha": "2026-10-06",
    })
    assert transfer.status_code == 200, transfer.text
    assert configure(client, mixed, tmp_path).status_code == 200
    response = export(client, mixed, "2026-10")
    assert response.status_code == 200, response.text
    text = pdf_text(Path(response.json()["history"][0]["path"]))
    usd = text.split("USD Resumen económico", 1)[1]
    assert "Transferencia entrante +15,00 0,00 +15,00" in usd
    assert "FX 1,2500" not in usd
    assert "Saldo final 15,00" in usd
    csv_entry, = csv_rows(response.json()["history"][0]["csvPath"])
    assert csv_entry["Tipo original"] == "Ingreso" and csv_entry["ExchangeRate"] == "1.25"
    assert csv_entry["TransferLinkId"]


def test_section_includes_apertura_inside_month_once():
    from datetime import datetime
    from domain.entities import Movement
    from domain.services.monthly_expenses import monthly_expense_section

    movements = [
        Movement(account_id="cash", occurred_at=datetime(2026, 10, 3), type="Saldo Inicial",
                 concept="Apertura de cuenta", amount=500, balance=500, currency="EUR"),
        Movement(account_id="cash", occurred_at=datetime(2026, 10, 4), type="Ingreso",
                 concept="Sueldo", amount=1000, balance=1500, currency="EUR"),
    ]
    from decimal import Decimal
    section = monthly_expense_section("EUR", movements, "2026-10")
    assert section["byType"][0] == {
        "label": "Apertura", "current": Decimal("500.00"), "previous": Decimal("0.00"),
        "currentRaw": Decimal("500"), "previousRaw": Decimal("0"),
        "difference": Decimal("500.00"),
        "conceptos": [{"concepto": "Apertura de cuenta", "current": Decimal("500.00"),
                       "previous": Decimal("0.00"), "difference": Decimal("500.00"),
                       "details": [{"concepto": "Apertura de cuenta", "subconcepto": None,
                                    "current": Decimal("500.00"), "previous": Decimal("0.00"),
                                    "difference": Decimal("500.00")}]}],
    }
    assert [entry["tipo"] for entry in section["entries"]] == ["Apertura", "Ingreso"]
    assert section["check"]["variacion"] == Decimal("1500.00")
    assert section["check"]["extracto"] == Decimal("1500")
    assert section["check"]["diferencia"] == Decimal("0")
    assert section["check"]["estado"] == "exacto"
    assert section["check"]["discrepancias"] == []
    assert section["reconciliation"]["otros"] == Decimal("500.00")


def test_fractional_amounts_keep_full_precision_in_check():
    from datetime import datetime
    from decimal import Decimal
    from domain.entities import Movement
    from domain.services.ledger import LedgerService
    from domain.services.monthly_expenses import monthly_expense_section

    movements = LedgerService().recalculate_balances([
        Movement("demo", datetime(2026, 10, 1, 0, 0, 0, i), "Ingreso", "Demo", 1.004, currency="EUR")
        for i in (1, 2, 3)
    ])
    section = monthly_expense_section("EUR", movements, "2026-10")
    assert [entry["importe"] for entry in section["entries"]] == [Decimal("1.004")] * 3
    assert section["check"]["variacion"] == Decimal("3.01")
    assert section["check"]["extracto"] == Decimal("3.012")
    assert section["check"]["diferencia"] == Decimal("0.002")
    assert section["check"]["estado"] == "exacto"
    assert section["check"]["discrepancias"] == []
    assert section["byType"][0]["current"] == Decimal("3.01")


def test_wrong_balance_still_marks_discrepancy():
    from datetime import datetime
    from decimal import Decimal
    from domain.entities import Movement
    from domain.services.ledger import LedgerService
    from domain.services.monthly_expenses import monthly_expense_section

    movements = LedgerService().recalculate_balances([
        Movement("demo", datetime(2026, 10, 1, 0, 0, 0, i), "Ingreso", "Demo", 1.004, currency="EUR")
        for i in (1, 2, 3)
    ])
    movements[-1].balance = round(movements[-1].balance + 1.0, 2)
    section = monthly_expense_section("EUR", movements, "2026-10")
    assert section["check"]["diferencia"] == Decimal("-0.998")
    assert section["check"]["estado"] == "discrepancia"
    assert len(section["check"]["discrepancias"]) == 1
    assert section["check"]["discrepancias"][0]["esperado"] == Decimal("3.01")


def test_real_cent_difference_is_discrepancy_not_rounding():
    from datetime import datetime
    from decimal import Decimal
    from domain.entities import Movement
    from domain.services.monthly_expenses import monthly_expense_section
    from infrastructure.expense_export_pdf import render_expense_pdf
    from pypdf import PdfReader
    from io import BytesIO

    movement = Movement("demo", datetime(2026, 10, 1), "Ingreso", "Demo", 10, balance=9.99, currency="EUR")
    section = monthly_expense_section("EUR", [movement], "2026-10")
    assert section["check"]["diferencia"] == Decimal("0.01")
    assert section["check"]["estado"] == "discrepancia"
    assert len(section["check"]["discrepancias"]) == 1
    assert section["check"]["discrepancias"][0]["esperado"] == Decimal("10.00")
    text = " ".join(" ".join(page.extract_text().split()) for page in PdfReader(BytesIO(render_expense_pdf("Demo", "2026-10", "2026-09", [section], "test"))).pages)
    assert "Discrepancia en el mes actual (2026-10)" in text
    assert "ledger" not in text.lower()


def test_fractional_carry_from_previous_month_is_exact():
    from datetime import datetime
    from decimal import Decimal
    from domain.entities import Movement
    from domain.services.ledger import LedgerService
    from domain.services.monthly_expenses import monthly_expense_section

    movements = LedgerService().recalculate_balances([
        Movement("demo", datetime(2026, 9, 15), "Ingreso", "Septiembre", 1.004, currency="EUR"),
        Movement("demo", datetime(2026, 10, 1), "Ingreso", "Octubre", 1.004, currency="EUR"),
    ])
    section = monthly_expense_section("EUR", movements, "2026-10")
    assert section["check"]["estado"] == "exacto"
    assert section["check"]["diferencia"] == Decimal("-0.006")
    assert section["previousCheck"]["estado"] == "exacto"


def test_intermediate_wrong_balance_detected_even_if_final_matches():
    from datetime import datetime
    from decimal import Decimal
    from domain.entities import Movement
    from domain.services.ledger import LedgerService
    from domain.services.monthly_expenses import monthly_expense_section

    movements = LedgerService().recalculate_balances([
        Movement("demo", datetime(2026, 10, 1), "Ingreso", "Uno", 10, currency="EUR"),
        Movement("demo", datetime(2026, 10, 2), "Ingreso", "Dos", 10, currency="EUR"),
        Movement("demo", datetime(2026, 10, 3), "Ingreso", "Tres", 10, currency="EUR"),
    ])
    movements[1].balance = 21.0
    section = monthly_expense_section("EUR", movements, "2026-10")
    assert section["check"]["diferencia"] == Decimal("0")
    assert section["check"]["estado"] == "discrepancia"
    assert [item["concepto"] for item in section["check"]["discrepancias"]] == ["Dos"]


def test_by_type_total_uses_raw_amounts_between_types():
    from datetime import datetime
    from decimal import Decimal
    from domain.entities import Movement
    from domain.services.ledger import LedgerService
    from domain.services.monthly_expenses import monthly_expense_section
    from infrastructure.expense_export_pdf import render_expense_pdf
    from pypdf import PdfReader
    from io import BytesIO

    movements = LedgerService().recalculate_balances([
        Movement("demo", datetime(2026, 10, 1), "Nómina", "Sueldo", 1.004, currency="EUR"),
        Movement("demo", datetime(2026, 10, 2), "Ingreso", "Extra", 1.004, currency="EUR"),
    ])
    section = monthly_expense_section("EUR", movements, "2026-10")
    assert [entry["currentRaw"] for entry in section["byType"]] == [Decimal("1.004"), Decimal("1.004")]
    text = " ".join(" ".join(page.extract_text().split()) for page in PdfReader(BytesIO(render_expense_pdf("Demo", "2026-10", "2026-09", [section], "test"))).pages)
    assert "Total +2,01 0,00 +2,01" in text
    assert "Total +2,00" not in text


def test_migration_preserves_existing_export_rows(tmp_path):
    db_path = tmp_path / "legacy.db"
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE accounts (id TEXT PRIMARY KEY, name TEXT, kind TEXT, currency TEXT DEFAULT 'EUR')")
    conn.execute("INSERT INTO accounts VALUES ('cash', 'Cash', 'CASH', 'EUR')")
    conn.execute("CREATE TABLE expense_export_settings (account_id TEXT PRIMARY KEY, folder TEXT, first_month TEXT)")
    conn.execute("CREATE TABLE expense_exports (account_id TEXT, month TEXT, path TEXT, pdf BLOB, exported_at TEXT, CHECK ((pdf IS NULL) != (exported_at IS NULL)), PRIMARY KEY (account_id, month))")
    conn.execute("INSERT INTO expense_export_settings VALUES ('cash', '/tmp', '2026-10')")
    conn.execute("INSERT INTO expense_exports VALUES ('cash', '2026-10', '/tmp/gastos.pdf', NULL, '2026-11-01T00:00:00')")
    conn.commit()
    conn.close()
    from infrastructure.persistence.sqlite.schema import ensure_schema
    conn = sqlite3.connect(db_path)
    ensure_schema(conn)
    row = conn.execute("SELECT month, version, exported_at, csv_path, csv FROM expense_exports").fetchone()
    assert row == ("2026-10", 1, "2026-11-01T00:00:00", None, None)
    columns = {entry[1] for entry in conn.execute("PRAGMA table_info(expense_exports)")}
    assert {"csv_path", "csv"} <= columns
    conn.close()


def test_csv_extract_preserves_types_currency_precision_quoting_and_order(owner, tmp_path):
    client, _ = owner
    account = create_account(client, "CSV sintético", currency="MIXED")
    assert add(client, account, "Ingreso", "Apertura; con, coma y \"comillas\"", 100.10, fecha="2026-09-01", currency="EUR").status_code == 200
    assert add(client, account, "Gasto", "Coche", 1.004, "Taller", "2026-10-02T10:11:12.123456", currency="EUR").status_code == 200
    assert add(client, account, "Gasto", "Coche", 25, "Seguro", "2026-10-03", currency="USD").status_code == 200
    assert configure(client, account, tmp_path).status_code == 200
    response = export(client, account, "2026-10")
    assert response.status_code == 200, response.text
    csv_path = Path(response.json()["history"][0]["csvPath"])
    raw = csv_path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")
    assert raw.decode("utf-8-sig").splitlines()[0] == "Cuenta;Fecha;Moneda;Tipo;Tipo original;Concepto;Subconcepto;Importe;Saldo;ID;TransferLinkId;ExchangeRate"
    rows = csv_rows(csv_path)
    assert [(row["Moneda"], row["Fecha"], row["Tipo"], row["Tipo original"], row["Importe"], row["Saldo"]) for row in rows] == [
        ("EUR", "2026-10-02 10:11:12.123456", "Gasto", "Gasto", "-1.004", "99.1"),
        ("USD", "2026-10-03 00:00:00.000000", "Gasto", "Gasto", "-25", "-25"),
    ]
    assert all(row["ID"] and len(row["ID"]) == 36 for row in rows)
    assert all(row["Cuenta"] == account for row in rows)
    text = pdf_text(response.json()["history"][0]["path"])
    assert "1.004" not in text and "2026-10-02 10:11:12.123456" not in text


def test_csv_collision_rolls_back_new_pdf_and_retry_succeeds(owner, tmp_path):
    client, _ = owner
    cash = create_account(client, "Par sintético")
    assert add(client, cash, "Gasto", "Coche", 10, fecha="2026-10-10").status_code == 200
    assert configure(client, cash, tmp_path).status_code == 200
    month_dir = tmp_path / "10-26"
    month_dir.mkdir()
    foreign = month_dir / "detalle-Par sintético.csv"
    foreign.write_bytes(b"foreign csv")
    assert export(client, cash, "2026-10").status_code == 409
    assert foreign.read_bytes() == b"foreign csv"
    assert not pdf_files(tmp_path)
    assert client.get(export_path(cash)).json()["history"] == []
    assert client.get(export_path(cash)).json()["pending"] == ["2026-10"]
    foreign.unlink()
    response = export(client, cash, "2026-10")
    assert response.status_code == 200, response.text
    assert len(pdf_files(tmp_path)) == 1 and len(csv_files(tmp_path)) == 1


def test_month_directory_symlink_is_rejected(owner, tmp_path):
    client, _ = owner
    cash = create_account(client, "Symlink sintético")
    assert configure(client, cash, tmp_path).status_code == 200
    outside = tmp_path / "outside"
    outside.mkdir()
    (tmp_path / "10-26").symlink_to(outside, target_is_directory=True)
    assert export(client, cash, "2026-10").status_code in (400, 409)
    assert list(outside.iterdir()) == []
    assert client.get(export_path(cash)).json()["history"] == []


def test_migration_from_version_schema_adds_csv_columns_and_keeps_pdf_only_history(tmp_path):
    db_path = tmp_path / "versioned.db"
    conn = sqlite3.connect(db_path)
    conn.execute("CREATE TABLE accounts (id TEXT PRIMARY KEY, name TEXT, kind TEXT, currency TEXT DEFAULT 'EUR')")
    conn.execute("INSERT INTO accounts VALUES ('cash', 'Cash', 'CASH', 'EUR')")
    conn.execute("CREATE TABLE expense_export_settings (account_id TEXT PRIMARY KEY, folder TEXT, first_month TEXT)")
    conn.execute("CREATE TABLE expense_exports (account_id TEXT, month TEXT, version INTEGER NOT NULL DEFAULT 1, path TEXT, pdf BLOB, exported_at TEXT, CHECK ((pdf IS NULL) != (exported_at IS NULL)), PRIMARY KEY (account_id, month, version))")
    conn.execute("INSERT INTO expense_export_settings VALUES ('cash', '/tmp', '2026-10')")
    conn.execute("INSERT INTO expense_exports VALUES ('cash', '2026-10', 2, '/tmp/gastos-v2.pdf', NULL, '2026-11-02T00:00:00')")
    conn.commit()
    conn.close()
    from infrastructure.persistence.sqlite.schema import ensure_schema
    conn = sqlite3.connect(db_path)
    ensure_schema(conn)
    row = conn.execute("SELECT month, version, path, csv_path, csv, exported_at FROM expense_exports").fetchone()
    assert row == ("2026-10", 2, "/tmp/gastos-v2.pdf", None, None, "2026-11-02T00:00:00")
    conn.close()


def test_section_entries_keys_unchanged_and_extract_entries_separate():
    from datetime import datetime
    from domain.entities import Movement
    from domain.services.monthly_expenses import monthly_expense_section, monthly_extract_entries

    movement = Movement(account_id="cash", occurred_at=datetime(2026, 10, 3, 4, 5, 6, 7), type="Gasto",
                        concept="Coche", amount=10, balance=90, currency="EUR")
    section = monthly_expense_section("EUR", [movement], "2026-10")
    assert list(section["entries"][0]) == ["fecha", "tipo", "concepto", "subconcepto", "importe", "saldo", "transfer_link_id", "exchange_rate"]
    entry, = monthly_extract_entries([movement], "2026-10")
    assert entry["id"] == str(movement.id) and entry["cuenta"] == "cash"
    assert entry["tipoOriginal"] == "Gasto" and entry["moneda"] == "EUR"
