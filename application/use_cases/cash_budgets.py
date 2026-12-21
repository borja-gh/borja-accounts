import math

from domain.entities import Account
from domain.exceptions import InvalidBudgetError
from domain.services.budgets import compute_budget_status, resolve_period, validate_budget_period
from domain.services.currencies import MIXED, in_currency, resolve_currency
from domain.value_objects import AccountKind

from .atomic import atomic_read, atomic_write


def _assert_cash(account: Account) -> None:
    if account.kind != AccountKind.CASH:
        raise InvalidBudgetError("Los presupuestos solo están disponibles para cuentas CASH")


def _parse_integer(data: dict, key: str, label: str) -> int:
    value = data.get(key)
    if isinstance(value, bool):
        raise InvalidBudgetError(f"{label} inválido")
    try:
        parsed = int(value)
    except (TypeError, ValueError):
        raise InvalidBudgetError(f"{label} inválido")
    if str(value).strip() != str(parsed) and not isinstance(value, int):
        raise InvalidBudgetError(f"{label} inválido")
    return parsed


def _budget_dict(budget, mixed: bool) -> dict:
    return {
        "id": budget.id,
        "accountId": budget.account_id,
        "periodType": budget.period_type,
        "year": budget.year,
        "month": budget.month,
        "amount": budget.amount,
        **({"currency": budget.currency} if mixed else {}),
    }


class GetCashBudgetsUseCase:
    def __init__(self, repository):
        self.repository = repository

    @atomic_read
    def execute(self, account_id: str, currency: str | None = None) -> dict:
        account = self.repository.get_account(account_id)
        _assert_cash(account)
        currency = resolve_currency(account.currency, currency)
        budgets = in_currency(self.repository.list_cash_budgets(account_id), currency)
        return {"budgets": [_budget_dict(b, account.currency == MIXED) for b in budgets]}


class UpsertCashBudgetUseCase:
    def __init__(self, repository):
        self.repository = repository

    @atomic_write
    def execute(self, account_id: str, data: dict) -> dict:
        account = self.repository.get_account(account_id)
        _assert_cash(account)
        currency = resolve_currency(account.currency, data.get("currency"))
        period_type = str(data.get("periodType") or "").strip()
        year = _parse_integer(data, "year", "Año")
        month = _parse_integer(data, "month", "Mes") if data.get("month") is not None else 0
        validate_budget_period(period_type, year, month)
        try:
            amount = float(data.get("amount"))
        except (TypeError, ValueError):
            raise InvalidBudgetError("Importe inválido")
        if not math.isfinite(amount) or amount < 0:
            raise InvalidBudgetError("El presupuesto debe ser mayor o igual que cero")
        budget = self.repository.upsert_cash_budget(account_id, period_type, year, month, amount, currency)
        return _budget_dict(budget, account.currency == MIXED)


class DeleteCashBudgetUseCase:
    def __init__(self, repository):
        self.repository = repository

    def execute(self, account_id: str, budget_id: int) -> None:
        _assert_cash(self.repository.get_account(account_id))
        self.repository.delete_cash_budget(account_id, budget_id)


class GetCashBudgetStatusUseCase:
    def __init__(self, repository):
        self.repository = repository

    @atomic_read
    def execute(self, account_id: str, period_type: str, year: int | None, month: int | None, reference,
                currency: str | None = None) -> dict:
        account = self.repository.get_account(account_id)
        _assert_cash(account)
        currency = resolve_currency(account.currency, currency)
        resolved_year, resolved_month = resolve_period(period_type, year, month, reference)
        budget = self.repository.get_cash_budget(account_id, period_type, resolved_year, resolved_month, currency)
        return compute_budget_status(
            in_currency(self.repository.load(account_id), currency), budget, period_type, resolved_year, resolved_month,
        )
