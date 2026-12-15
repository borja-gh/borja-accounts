"""
Ranking por concepto (agrupar, media/mes o total, top-N) -- la parte de
cálculo que comparten chartGastos (Tipo=Gasto, top 20) y chartCarteras
(Tipo=Inversión, top 12) en index.html. Ambas eran el mismo algoritmo
duplicado sobre un tipo y un top-N distintos.
"""
from datetime import datetime
from math import sqrt
from zoneinfo import ZoneInfo

from domain.entities import Movement
from domain.services.period_filter import filter_by_field, months_between, parse_custom_range, shift_ym

TZ = ZoneInfo("Europe/Madrid")

_MONTHS_FOR_RANGE = {"1m": 1, "3m": 3, "6m": 6}


def _fecha_str(m: Movement) -> str:
    return m.occurred_at.strftime("%Y-%m-%d %H:%M:%S")


def _r2(v: float) -> float:
    return round(v, 2)


def n_months_for_range(items: list[Movement], range_type: str) -> int:
    if range_type in (None, "all", "year", "custom"):
        return len({_fecha_str(m)[:7] for m in items}) or 1
    return _MONTHS_FOR_RANGE.get(range_type, 1)


def _range_month_bounds(
    range_type: str, year: int | str | None, reference_local: datetime
) -> tuple[str | None, str]:
    reference_month = reference_local.strftime("%Y-%m")
    if range_type in (None, "all"):
        return None, reference_month
    if range_type == "custom":
        start_month, end_month = parse_custom_range(year)
        return start_month, min(end_month, reference_month)
    if range_type == "year":
        start_month = f"{year}-01"
        return start_month, min(f"{year}-12", reference_month)
    months = _MONTHS_FOR_RANGE.get(range_type)
    if months is not None:
        return shift_ym(reference_month, 1 - months), reference_month
    return None, reference_month


def _record_start_month(movements: list[Movement], default: str) -> str:
    return min((_fecha_str(movement)[:7] for movement in movements), default=default)


def monthly_concept_details(
    movements: list[Movement], tipo: str, concepts: list[str], range_type: str,
    year: int | str | None, reference: datetime,
) -> tuple[list[str], dict[str, dict[str, float | int | list[float]]]]:
    reference_local = reference.astimezone(TZ)
    range_start, range_end = _range_month_bounds(range_type, year, reference_local)
    start_month = range_start or _record_start_month(movements, range_end)
    starts = {concept: start_month for concept in concepts}
    ends = {concept: max(starts[concept], range_end) for concept in concepts}
    first_shared_month = min(starts.values())
    months = [
        shift_ym(first_shared_month, offset)
        for offset in range(months_between(first_shared_month, max(ends.values())))
    ]
    monthly_totals = {concept: {} for concept in concepts}
    filtered = filter_by_field(movements, _fecha_str, range_type, year, reference_local)
    for movement in filtered:
        if movement.type != tipo or movement.amount is None or movement.concept not in concepts:
            continue
        month = _fecha_str(movement)[:7]
        if starts[movement.concept] <= month <= ends[movement.concept]:
            monthly_totals[movement.concept][month] = (
                monthly_totals[movement.concept].get(month, 0.0) + movement.amount
            )

    details: dict[str, dict[str, float | int | list[float]]] = {}
    for concept in concepts:
        concept_months = [
            shift_ym(starts[concept], offset)
            for offset in range(months_between(starts[concept], ends[concept]))
        ]
        values = [monthly_totals[concept].get(month, 0.0) for month in concept_months]
        average = sum(values) / len(values)
        deviation = sqrt(sum((value - average) ** 2 for value in values) / len(values))
        details[concept] = {
            "mesesConGasto": sum(value > 0 for value in values),
            "mesesEvaluados": len(values),
            "desviacion": _r2(deviation),
            "mensual": [monthly_totals[concept].get(month, 0.0) for month in months],
        }
    return months, details


def rank_by_concept(
    movements: list[Movement],
    tipo: str,
    range_type: str,
    year: int | str | None,
    reference: datetime,
    mode: str,
    limit: int | None = None,
    currency_symbol: str = "€",
    average_from_first_occurrence: bool = False,
    signed_values: bool = False,
) -> tuple[list[tuple[str, float]], str, bool]:
    """Devuelve (entries, hover_suffix, has_items); con `limit` recorta a N.
    signed_values conserva ceros y negativos y ordena por magnitud;
    el resto ordena los valores positivos de mayor a menor.
    has_items indica si había movimientos del tipo en el rango."""
    reference_local = reference.astimezone(TZ)
    filtered = filter_by_field(movements, _fecha_str, range_type, year, reference_local)
    items = [m for m in filtered if m.type == tipo and m.amount is not None]
    hover_suffix = f"{currency_symbol}/mes" if mode == "media" else currency_symbol
    if not items:
        return [], hover_suffix, False

    by_concepto: dict[str, float] = {}
    for m in items:
        by_concepto[m.concept] = by_concepto.get(m.concept, 0.0) + m.amount

    if mode == "media":
        if average_from_first_occurrence:
            range_start, range_end = _range_month_bounds(range_type, year, reference_local)
            total_range_start = range_start or _record_start_month(movements, range_end)
            n_months = months_between(total_range_start, range_end)
            entries = [(concept, _r2(total / n_months)) for concept, total in by_concepto.items()]
        else:
            n_months = n_months_for_range(items, range_type)
            entries = [(c, _r2(t / n_months)) for c, t in by_concepto.items()]
    else:
        entries = [(c, _r2(t)) for c, t in by_concepto.items()]

    if not signed_values:
        entries = [(c, v) for c, v in entries if v > 0]
    entries.sort(key=lambda kv: abs(kv[1]) if signed_values else kv[1], reverse=True)
    return (entries if limit is None else entries[:limit]), hover_suffix, True
