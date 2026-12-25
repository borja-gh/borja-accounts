from datetime import datetime

from domain.services.currencies import in_currency, resolve_currency
from domain.services.kpi import KPIResult, compute_kpis

from .atomic import atomic_read


class GetAccountKPIsUseCase:
    def __init__(self, repository):
        self.repository = repository

    @atomic_read
    def execute(self, account_id: str, kpi_type: str, reference: datetime, custom_range: str | None = None, currency: str | None = None) -> KPIResult:
        account = self.repository.get_account(account_id)
        currency = resolve_currency(account.currency, currency)
        movements = in_currency(self.repository.load(account_id), currency)
        return compute_kpis(movements, kpi_type, reference, custom_range, account.kind)
