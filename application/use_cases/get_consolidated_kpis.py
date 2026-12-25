from datetime import datetime
from zoneinfo import ZoneInfo

from domain.exceptions import FxRateUnavailableError, InvalidAmountError
from domain.services.consolidated_kpi import (
    DesgloseRow, Flows, account_flows, build_consolidated, historical_window, period_bounds, period_predicates, reconcile,
)
from domain.services.currencies import MIXED, CURRENCIES, in_currency
from domain.services.period_filter import month_start

TZ = ZoneInfo("Europe/Madrid")


class GetConsolidatedKPIsUseCase:
    """Suma los flujos de todas las cuentas en una divisa. Cada divisa de
    cuenta se convierte con un único tipo de cambio al contado (el mismo que
    usa el capital estimado de la cabecera), no al del día de cada movimiento."""

    def __init__(self, repository, market_data):
        self.repository = repository
        self.market_data = market_data

    def execute(self, currency: str, kpi_type: str, reference: datetime, custom_range: str | None = None,
                account_ids=None):
        target = (currency or "").upper()
        if target not in CURRENCIES:
            raise InvalidAmountError("Solo se consolida en EUR o USD")

        reference_local = reference.astimezone(TZ)
        curr_in, prev_in = period_predicates(kpi_type, reference_local, custom_range)
        bounds = period_bounds(kpi_type, reference_local, custom_range)
        with self.repository.transaction(write=False):
            accounts = [(account, list(self.repository.load(account.id)))
                        for account in self.repository.list_accounts()
                        if account_ids is None or account.id in account_ids]
        first_ym = min((m.occurred_at.strftime("%Y-%m") for _, movements in accounts for m in movements), default=None)
        window = historical_window(kpi_type, reference_local, first_ym, custom_range)
        rates: dict[str, float] = {}

        def rate_to_target(source: str) -> float:
            if source == target:
                return 1.0
            if source not in rates:
                value = self.market_data.get_fx_rate(source, target)
                if value is None:
                    raise FxRateUnavailableError(f"No se pudo consultar {source}→{target}")
                rates[source] = value
            return rates[source]

        curr_total = Flows()
        prev_total = Flows()
        historical_total = Flows()
        desglose: list[DesgloseRow] = []
        for account, movements in accounts:
            groups = [(account.currency, movements)]
            if account.currency == MIXED:
                groups = [(source, in_currency(movements, source)) for source in dict.fromkeys(m.currency for m in movements)]
            for source, rows in groups:
                rate = rate_to_target(source)
                curr_flows = account_flows(account.kind, rows, curr_in)
                curr_total = curr_total + curr_flows.scaled(rate)
                prev_total = prev_total + account_flows(account.kind, rows, prev_in).scaled(rate)
                if window:
                    from_ym, end_ym, _ = window
                    historical_total = historical_total + account_flows(
                        account.kind, rows, lambda s: month_start(from_ym) <= s < month_start(end_ym),
                    ).scaled(rate)
                desglose.append(DesgloseRow(
                    account_id=account.id, name=account.name, kind=account.kind, currency=source, rate=rate,
                    ingresos_cash=round(curr_flows.ingresos_cash, 2), ingresos_pnl=round(curr_flows.ingresos_pnl, 2),
                    gastos_brutos=round(curr_flows.gastos_brutos, 2), devoluciones=round(curr_flows.devoluciones, 2),
                    gastos=round(curr_flows.gastos, 2),
                    balance=round(curr_flows.ingresos_cash + curr_flows.ingresos_pnl - curr_flows.gastos, 2),
                    balance_convertido=round((curr_flows.ingresos_cash + curr_flows.ingresos_pnl - curr_flows.gastos) * rate, 2),
                    conciliacion=reconcile(account.kind, rows, curr_flows, bounds),
                ))

        return build_consolidated(target, curr_total, prev_total, historical_total, window, desglose)
