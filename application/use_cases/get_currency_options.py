from dataclasses import dataclass

from domain.services.account_currency import reversion_block, revert_to
from domain.services.currencies import CURRENCIES, latest_balance

from .atomic import atomic_read


@dataclass
class CurrencyByCurrency:
    movement_count: int
    holding_count: int
    balance: float


@dataclass
class CurrencyOptions:
    currency: str
    revert_to: str | None
    blocked_reason: str | None
    by_currency: dict[str, CurrencyByCurrency]


class GetCurrencyOptionsUseCase:
    def __init__(self, repository):
        self.repository = repository

    @atomic_read
    def execute(self, account_id: str) -> CurrencyOptions:
        account = self.repository.get_account(account_id)
        movements = self.repository.load(account_id)
        holdings = self.repository.list_portfolio_holdings(account_id)
        budgets = self.repository.list_cash_budgets(account_id)
        by_currency = {
            currency: CurrencyByCurrency(
                movement_count=sum(1 for m in movements if m.currency == currency),
                holding_count=sum(1 for h in holdings if h.currency == currency),
                balance=round(latest_balance(movements, currency), 2),
            )
            for currency in CURRENCIES
        }
        return CurrencyOptions(
            currency=account.currency,
            revert_to=revert_to(account, movements, holdings, budgets),
            blocked_reason=reversion_block(account, movements, holdings, budgets),
            by_currency=by_currency,
        )
