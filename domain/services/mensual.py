"""Traducción de la parte de cálculo de chartMensual (index.html, cuenta CASH)."""
from datetime import datetime
from zoneinfo import ZoneInfo

from domain.entities import Movement
from domain.services.calendar import month_key
from domain.services.kpi import net_flows
from domain.services.period_filter import filter_by_field, months_between, parse_custom_range, shift_ym
from domain.value_objects import AccountKind

TZ = ZoneInfo("Europe/Madrid")


def _fecha_str(m: Movement) -> str:
    return m.occurred_at.strftime("%Y-%m-%d %H:%M:%S")


def _window_bounds(movements: list[Movement], range_type: str, year: int | str | None, reference_local: datetime) -> tuple[str, str] | None:
    current_month = month_key(reference_local)
    if range_type == "custom":
        start, end = parse_custom_range(year)
    elif range_type == "year":
        start = f"{year}-01"
        end = min(f"{year}-12", current_month)
    elif range_type in ("1m", "3m", "6m"):
        start, end = shift_ym(current_month, 1 - int(range_type[:-1])), current_month
    else:
        first = min((_fecha_str(m)[:7] for m in movements), default=None)
        if first is None or first > current_month:
            return None
        start, end = first, current_month
    return (start, end) if end >= start else None


def compute_mensual(movements: list[Movement], range_type: str, year: int | str | None, reference: datetime,
                    kind: AccountKind = AccountKind.CASH) -> dict:
    reference_local = reference.astimezone(TZ)
    filtered = filter_by_field(movements, _fecha_str, range_type, year, reference_local)

    meses = sorted({_fecha_str(m)[:7] for m in filtered})
    flows = [net_flows(filtered, lambda m, ym=ym: _fecha_str(m)[:7] == ym, kind) for ym in meses]

    media_balance = None
    bounds = _window_bounds(movements, range_type, year, reference_local)
    if bounds is not None:
        start, end = bounds
        count = months_between(start, end)
        if count > 1 and any(start <= ym <= end for ym in meses):
            total = sum(flow["balance"] for ym, flow in zip(meses, flows) if start <= ym <= end)
            media_balance = round(total / count, 2)

    return {
        "meses": meses,
        "ingresos": [f["ingresos"] for f in flows],
        "gastosBrutos": [f["gastosBrutos"] for f in flows],
        "devoluciones": [f["devoluciones"] for f in flows],
        "gastos": [f["gastos"] for f in flows],
        "balance": [f["balance"] for f in flows],
        "mediaBalance": media_balance,
    }
