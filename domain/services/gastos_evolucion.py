from datetime import datetime
from zoneinfo import ZoneInfo

from domain.entities import Movement
from domain.services.period_filter import months_between, parse_custom_range, shift_ym
from domain.services.expenses import gross_expense_amount, is_external_outflow, refund_amount
from domain.value_objects import AccountKind


def _series(length):
    return {"gastosBrutos": [0.0] * length, "devoluciones": [0.0] * length, "gastos": [0.0] * length}


def _accumulate(series, index, gross, refunds):
    if index is not None:
        series["gastosBrutos"][index] += gross
        series["devoluciones"][index] += refunds
        series["gastos"][index] += gross - refunds


def _rounded(series):
    return {key: [round(value, 2) for value in values] for key, values in series.items()}


def compute_gastos_evolucion(
    movements: list[Movement], range_type: str, year: int | str | None, reference: datetime,
    kind: AccountKind | None = None,
) -> dict:
    current_month = reference.astimezone(ZoneInfo("Europe/Madrid")).strftime("%Y-%m")
    if range_type == "custom":
        start, end = parse_custom_range(year)
    elif range_type == "year":
        start, end = f"{year}-01", min(f"{year}-12", current_month)
    elif range_type in ("1m", "3m", "6m"):
        start, end = shift_ym(current_month, 1 - int(range_type[:-1])), current_month
    else:
        start = min((m.occurred_at.strftime("%Y-%m") for m in movements), default=current_month)
        end = current_month
    months = [shift_ym(start, offset) for offset in range(months_between(start, end))]
    month_indexes = {month: index for index, month in enumerate(months)}
    totals = _series(len(months))
    concepts = {}
    for movement in movements:
        if (movement.type not in ("Gasto", "Devolución")
                and not (is_external_outflow(movement) and kind in (None, AccountKind.CASH))) or movement.amount is None:
            continue
        concept = concepts.setdefault(movement.concept, {
            "concepto": movement.concept, **_series(len(months)), "subconceptos": {},
        })
        subconcept = concept["subconceptos"].setdefault(movement.subconcept, {
            "subconcepto": movement.subconcept, **_series(len(months)),
        })
        index = month_indexes.get(movement.occurred_at.strftime("%Y-%m"))
        gross = gross_expense_amount(movement, kind)
        refunds = refund_amount(movement)
        _accumulate(totals, index, gross, refunds)
        _accumulate(concept, index, gross, refunds)
        _accumulate(subconcept, index, gross, refunds)
    entries = []
    for name in sorted(concepts):
        concept = concepts[name]
        concept.update(_rounded({key: concept[key] for key in ("gastosBrutos", "devoluciones", "gastos")}))
        concept["subconceptos"] = [
            {"subconcepto": name, **_rounded({key: item[key] for key in ("gastosBrutos", "devoluciones", "gastos")})}
            for name, item in sorted(concept["subconceptos"].items(), key=lambda pair: (pair[0] is None, pair[0] or ""))
        ]
        entries.append(concept)
    return {"meses": months, **_rounded(totals), "conceptos": entries}
