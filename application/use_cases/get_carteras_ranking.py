from datetime import datetime

from domain.services.currencies import in_currency, resolve_currency
from domain.services.carteras_ranking import compute_carteras_ranking
from domain.services.portfolio_holdings import holdings_as_synthetic_movements
from domain.value_objects import CURRENCY_SYMBOLS

from .atomic import atomic_read


class GetCarterasRankingUseCase:
    def __init__(self, repository):
        self.repository = repository

    @atomic_read
    def execute(self, account_id: str, range_type: str, year: int | str | None,
                reference: datetime, mode: str, currency: str | None = None) -> dict:
        account = self.repository.get_account(account_id)
        currency = resolve_currency(account.currency, currency)
        holdings = in_currency(self.repository.list_portfolio_holdings(account_id), currency)
        synthetic = holdings_as_synthetic_movements(holdings)
        symbol = CURRENCY_SYMBOLS[currency]
        return compute_carteras_ranking(synthetic, range_type, year, reference, mode, currency_symbol=symbol)
