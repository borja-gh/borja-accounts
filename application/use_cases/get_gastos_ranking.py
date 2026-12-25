from datetime import datetime

from domain.services.currencies import in_currency, resolve_currency
from domain.services.gastos import compute_gastos_ranking
from domain.value_objects import CURRENCY_SYMBOLS

from .atomic import atomic_read


class GetGastosRankingUseCase:
    def __init__(self, repository):
        self.repository = repository

    @atomic_read
    def execute(self, account_id: str, range_type: str, year: int | str | None,
                reference: datetime, mode: str, currency: str | None = None) -> dict:
        account = self.repository.get_account(account_id)
        currency = resolve_currency(account.currency, currency)
        movements = in_currency(self.repository.load(account_id), currency)
        ranking = compute_gastos_ranking(movements, range_type, year, reference, mode,
                                         currency_symbol=CURRENCY_SYMBOLS[currency], kind=account.kind)
        return {"ranking": ranking}
