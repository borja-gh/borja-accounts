from datetime import datetime

from domain.services.currencies import in_currency, resolve_currency
from domain.services.mensual import compute_mensual

from .atomic import atomic_read


class GetMensualEvolucionUseCase:
    def __init__(self, repository):
        self.repository = repository

    @atomic_read
    def execute(self, account_id: str, range_type: str, year: int | str | None, reference: datetime, currency: str | None = None) -> dict:
        account = self.repository.get_account(account_id)
        currency = resolve_currency(account.currency, currency)
        movements = in_currency(self.repository.load(account_id), currency)
        return compute_mensual(movements, range_type, year, reference, account.kind)
