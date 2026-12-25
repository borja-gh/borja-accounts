from datetime import datetime

from domain.services.currencies import in_currency, resolve_currency
from domain.services.gastos import compute_gasto_alert

from .atomic import atomic_read


class GetGastosMesActualUseCase:
    """Alerta de gasto del mes (GastoAlert)."""

    def __init__(self, repository):
        self.repository = repository

    @atomic_read
    def execute(self, account_id: str, reference: datetime, currency: str | None = None) -> dict:
        account = self.repository.get_account(account_id)
        currency = resolve_currency(account.currency, currency)
        movements = in_currency(self.repository.load(account_id), currency)
        alert = compute_gasto_alert(movements, reference, account.kind)
        return {
            "alert": None if alert is None else {
                "curTotal": alert.cur_total, "avg": alert.avg, "diff": alert.diff,
                "pct": alert.pct, "monthsCount": alert.months_count, "isWarning": alert.is_warning,
            },
        }
