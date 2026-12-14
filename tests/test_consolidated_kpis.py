import os
import sys
import tempfile
from datetime import datetime, timezone

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from application.use_cases.add_movement import AddMovementUseCase
from application.use_cases.create_account import CreateAccountUseCase
from application.use_cases.create_portfolio_holding import CreatePortfolioHoldingUseCase
from application.use_cases.get_consolidated_kpis import GetConsolidatedKPIsUseCase
from application.use_cases.update_portfolio_holding import UpdatePortfolioHoldingUseCase
from domain.exceptions import FxRateUnavailableError
from domain.entities import Account, Movement
from domain.services.ledger import LedgerService
from domain.value_objects import AccountKind
from infrastructure.persistence.sqlite.repository import SQLiteMovementRepository

NOW = datetime(2026, 7, 15, 12, tzinfo=timezone.utc)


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


def _cuentas(repository, ledger):
    cash = CreateAccountUseCase(repository, ledger).execute(
        {"name": "Cash", "kind": "CASH", "currency": "EUR", "initialBalance": 500}
    )
    inv = CreateAccountUseCase(repository, ledger).execute(
        {"name": "Inv", "kind": "INVESTMENT", "currency": "USD", "initialBalance": 2000}
    )
    add = AddMovementUseCase(repository, ledger)
    add.execute(cash.id, {"tipo": "Nómina", "concepto": "Nómina julio", "total": 1000, "fecha": "2026-07-01"})
    add.execute(cash.id, {"tipo": "Gasto", "concepto": "Super", "total": 200, "fecha": "2026-07-05"})
    add.execute(cash.id, {"tipo": "Devolución", "concepto": "Super", "total": 50, "fecha": "2026-07-06"})
    add.execute(cash.id, {"tipo": "Gasto", "concepto": "Junio", "total": 99, "fecha": "2026-06-20"})
    add.execute(inv.id, {"tipo": "Gasto", "concepto": "Comisiones", "total": 500, "fecha": "2026-07-03"})

    holding = CreatePortfolioHoldingUseCase(repository, ledger).execute(inv.id, {
        "portfolio": "Core", "ticker": "AAPL", "shares": 10, "price": 100, "fecha": "2026-07-02",
    })
    UpdatePortfolioHoldingUseCase(repository, ledger).execute(
        inv.id, holding["id"], {"closePrice": 120, "fecha": "2026-07-10 12:00:00"}
    )
    return cash, inv


def test_consolidado_suma_nomina_pnl_convertido_y_gastos_netos(repository, ledger):
    _cuentas(repository, ledger)
    market = FakeMarket({("USD", "EUR"): 0.9})

    kpi = GetConsolidatedKPIsUseCase(repository, market).execute("EUR", "mes", NOW)

    assert kpi.ingresos_cash == 1000
    assert kpi.ingresos_pnl == 180.0
    assert kpi.ingresos == 1180.0
    assert kpi.gastos == 150.0
    assert kpi.balance == 1030.0
    assert market.calls == [("USD", "EUR")]


def test_transferencia_entrante_no_cuenta_como_ingreso(repository, ledger):
    cash, inv = _cuentas(repository, ledger)
    from application.use_cases.transfer_between_accounts import TransferBetweenAccountsUseCase
    TransferBetweenAccountsUseCase(repository, ledger, {cash.id, inv.id}).execute(
        {"origen": cash.id, "destino": inv.id, "total": 300, "fecha": "2026-07-08", "exchangeRate": 1.1}
    )

    kpi = GetConsolidatedKPIsUseCase(repository, FakeMarket({("USD", "EUR"): 0.9})).execute("EUR", "mes", NOW)

    assert kpi.ingresos_cash == 1000
    assert kpi.gastos == 150


def test_divisa_de_destino_sin_tipo_de_cambio_falla(repository, ledger):
    _cuentas(repository, ledger)

    with pytest.raises(FxRateUnavailableError):
        GetConsolidatedKPIsUseCase(repository, FakeMarket({})).execute("EUR", "mes", NOW)


def test_consolidado_en_la_misma_divisa_no_consulta_tipo_de_cambio(repository, ledger):
    _cuentas(repository, ledger)
    market = FakeMarket({("EUR", "USD"): 1.1})

    kpi = GetConsolidatedKPIsUseCase(repository, market).execute("USD", "mes", NOW)

    assert market.calls == [("EUR", "USD")]
    assert kpi.currency == "USD"
    assert kpi.ingresos_cash == 1100.0
    assert kpi.ingresos_pnl == 200.0
    assert kpi.gastos == 165.0


def test_trimestre_es_natural_y_compara_con_el_anterior(repository, ledger):
    cash, _ = _cuentas(repository, ledger)
    AddMovementUseCase(repository, ledger).execute(
        cash.id, {"tipo": "Nómina", "concepto": "Nómina septiembre", "total": 500, "fecha": "2026-09-30"}
    )
    noviembre = datetime(2026, 11, 18, 12, tzinfo=timezone.utc)
    market = FakeMarket({("USD", "EUR"): 0.9})

    kpi = GetConsolidatedKPIsUseCase(repository, market).execute("EUR", "trimestre", noviembre)

    assert kpi.ingresos_cash == 0
    assert kpi.ingresos_delta == -1680.0
    assert kpi.gastos_delta == -150.0


def _synthetic_account(repository, account_id, rows, kind=AccountKind.CASH, currency="EUR"):
    account = Account(id=account_id, name=account_id, kind=kind, currency=currency)
    repository.create_account(account)
    repository.save(account_id, [
        Movement(account_id=account_id, occurred_at=datetime.fromisoformat(date), type=movement_type, concept="Test", amount=amount)
        for date, movement_type, amount in rows
    ])
    return account


@pytest.mark.parametrize("period,periods,from_ym,average_income,average_expenses", [
    ("mes", 25, "2024-12", 14.4, 7.2),
    ("trimestre", 9, "2024-10", 40, 20),
    ("año", 3, "2024-01", 120, 60),
])
def test_historical_average_includes_empty_periods_and_partial_first_period(repository, period, periods, from_ym, average_income, average_expenses):
    _synthetic_account(repository, "cash", [
        ("2024-12-20", "Ingreso", 120), ("2024-12-21", "Gasto", 60),
        ("2026-12-31T23:59:59", "Ingreso", 240), ("2026-12-31T23:59:59", "Gasto", 120),
        ("2027-01-01", "Ingreso", 200), ("2027-01-02", "Gasto", 50),
        ("2030-01-01", "Ingreso", 9000),
    ])
    kpi = GetConsolidatedKPIsUseCase(repository, FakeMarket({})).execute(
        "EUR", period, datetime(2026, 12, 31, 23, 30, tzinfo=timezone.utc),
    )
    average = kpi.historical_average
    assert (average.periods, average.from_ym, average.to_ym) == (periods, from_ym, "2026-12")
    assert average.ingresos == average_income
    assert average.gastos == average_expenses
    assert average.balance == round(average_income - average_expenses, 2)
    assert average.ingresos_delta == round(200 - average_income, 2)
    assert average.gastos_delta == round(50 - average_expenses, 2)
    assert average.balance_delta == round(150 - average.balance, 2)
    assert (kpi.ingresos_delta, kpi.gastos_delta, kpi.balance_delta) == (-40, -70, 30)


@pytest.mark.parametrize("rows", [[], [("2026-07-01", "Ingreso", 100)], [("2030-01-01", "Ingreso", 100)]])
def test_no_historical_average_without_an_earlier_observed_period(repository, rows):
    _synthetic_account(repository, "cash", rows)
    kpi = GetConsolidatedKPIsUseCase(repository, FakeMarket({})).execute("EUR", "mes", NOW)
    assert kpi.historical_average is None


def test_zero_historical_average_is_available_and_does_not_drop_refunds(repository):
    _synthetic_account(repository, "cash", [
        ("2026-06-01", "Gasto", 100), ("2026-06-02", "Devolución", 100),
        ("2026-07-01", "Devolución", 50),
    ])
    kpi = GetConsolidatedKPIsUseCase(repository, FakeMarket({})).execute("EUR", "mes", NOW)
    assert kpi.historical_average.periods == 1
    assert kpi.historical_average.gastos == 0
    assert kpi.historical_average.gastos_delta == -50
    assert kpi.historical_average.balance_delta == 50


def test_custom_average_uses_non_overlapping_blocks_before_selected_range(repository):
    _synthetic_account(repository, "cash", [
        ("2025-12-20", "Ingreso", 120), ("2026-03-01", "Ingreso", 240),
        ("2026-05-01", "Ingreso", 100), ("2026-06-30T23:59:59", "Ingreso", 200),
        ("2026-07-01", "Ingreso", 900),
    ])
    kpi = GetConsolidatedKPIsUseCase(repository, FakeMarket({})).execute("EUR", "custom", NOW, "2026-05:2026-06")
    average = kpi.historical_average
    assert (average.periods, average.from_ym, average.to_ym) == (3, "2025-11", "2026-04")
    assert average.ingresos == 120
    assert average.ingresos_delta == 180
    assert kpi.ingresos == 300
    assert kpi.ingresos_delta == 60


def test_future_custom_range_does_not_add_unfinished_periods_to_average(repository):
    _synthetic_account(repository, "cash", [
        ("2026-05-20", "Ingreso", 120), ("2026-07-01", "Ingreso", 900),
        ("2026-08-01", "Ingreso", 900), ("2026-09-01", "Ingreso", 200),
    ])
    kpi = GetConsolidatedKPIsUseCase(repository, FakeMarket({})).execute("EUR", "custom", NOW, "2026-09:2026-10")
    average = kpi.historical_average
    assert (average.periods, average.from_ym, average.to_ym) == (1, "2026-05", "2026-06")
    assert average.ingresos == 120
    assert average.ingresos_delta == 80


@pytest.mark.parametrize("currency,rate,expected", [
    ("EUR", {("USD", "EUR"): 0.9}, (115, 21.33, 93.67, 185)),
    ("USD", {("EUR", "USD"): 1.1}, (127.33, 23.33, 104, 202.67)),
])
def test_average_uses_shared_calendar_fx_and_realized_pnl_without_transfers(repository, currency, rate, expected):
    import uuid

    _synthetic_account(repository, "eur", [("2026-01-15", "Ingreso", 120), ("2026-01-20", "Gasto", 100), ("2026-04-01", "Ingreso", 300)])
    _synthetic_account(repository, "usd", [("2026-03-01", "Ingreso", 200), ("2026-03-02", "Gasto", 50), ("2026-03-03", "Devolución", 90)], currency="USD")
    _synthetic_account(repository, "inv", [("2026-01-20", "Inversión", 100), ("2026-02-01", "Gasto", 888), ("2026-03-10", "Inversión_r", 150)], kind=AccountKind.INVESTMENT, currency="USD")
    movements = repository.load("eur")
    movements.append(Movement(account_id="eur", occurred_at=datetime(2026, 2, 1), type="Ingreso", concept="Transfer", amount=999, transfer_link_id=uuid.uuid4()))
    repository.save("eur", movements)
    market = FakeMarket(rate)

    kpi = GetConsolidatedKPIsUseCase(repository, market).execute(currency, "mes", datetime(2026, 4, 15, tzinfo=timezone.utc))

    average = kpi.historical_average
    assert average.periods == 3
    assert (average.ingresos, average.gastos, average.balance, average.ingresos_delta) == expected
    assert market.calls == list(rate)


def test_http_consolidated_adds_nullable_average_and_preserves_previous_deltas(repository, monkeypatch):
    import importlib.util
    from pathlib import Path
    from fastapi.testclient import TestClient

    monkeypatch.setenv("BORJA_ACCOUNTS_DB", repository.db_path)
    monkeypatch.setenv("ACCOUNTS_ASSISTANT_ENABLED", "0")
    spec = importlib.util.spec_from_file_location("app_consolidated_test", Path(__file__).resolve().parents[1] / "app" / "main.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    monkeypatch.setattr(module, "_reference_now", lambda: NOW)
    client = TestClient(module.app)
    assert client.get("/api/kpis/consolidated").json()["historicalAverage"] is None
    _synthetic_account(repository, "cash", [("2026-05-15", "Ingreso", 200), ("2026-06-01", "Gasto", 100), ("2026-07-01", "Ingreso", 300)])

    result = client.get("/api/kpis/consolidated?period=mes&currency=EUR")

    assert result.status_code == 200
    assert result.json()["historicalAverage"] == {
        "periods": 2, "fromYm": "2026-05", "toYm": "2026-06", "ingresos": 100, "gastos": 50, "balance": 50,
        "ingresosDelta": {"diff": 200}, "gastosDelta": {"diff": -50}, "balanceDelta": {"diff": 250},
    }
    assert result.json()["ingresosDelta"] == {"diff": 300}
    assert result.json()["gastosDelta"] == {"diff": -100}
    assert result.json()["balanceDelta"] == {"diff": 400}
    assert client.get("/api/kpis/consolidated?period=custom&range=invalid").status_code == 400
