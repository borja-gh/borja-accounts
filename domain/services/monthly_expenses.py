from datetime import datetime

from domain.entities import Movement
from domain.services.expenses import expense_amount
from domain.services.kpi import net_flows
from domain.services.period_filter import month_end_exclusive, month_start, shift_ym


def _r2(value: float) -> float:
    return round(value, 2)


def _month_of(movement: Movement) -> str:
    return movement.occurred_at.strftime("%Y-%m")


def _in_month(month: str):
    return lambda movement: _month_of(movement) == month


def _gross_and_returns(movements: list[Movement], month: str) -> tuple[float, float]:
    gross = returns = 0.0
    for movement in movements:
        if _month_of(movement) != month:
            continue
        amount = expense_amount(movement)
        if amount > 0:
            gross += amount
        elif amount < 0:
            returns += -amount
    return _r2(gross), _r2(returns)


def _summary(movements: list[Movement], month: str) -> dict:
    flows = net_flows(movements, _in_month(month))
    gross, returns = _gross_and_returns(movements, month)
    return {
        "ingresos": flows["ingresos"],
        "gastosBrutos": gross,
        "devoluciones": returns,
        "gastosNetos": flows["gastos"],
        "balance": flows["balance"],
    }


def _reconciliation(movements: list[Movement], month: str, summary: dict) -> dict:
    start = month_start(month)
    end = month_end_exclusive(month)
    ordered = sorted(movements, key=lambda movement: movement.occurred_at)
    opening = 0.0
    closing = 0.0
    for movement in ordered:
        stamp = movement.occurred_at.strftime("%Y-%m-%d %H:%M:%S.%f")
        if stamp < start:
            opening = movement.balance
        elif stamp < end:
            closing = movement.balance
    closing = opening if not any(start <= movement.occurred_at.strftime("%Y-%m-%d %H:%M:%S.%f") < end for movement in ordered) else closing
    transfers_in = transfers_out = 0.0
    for movement in ordered:
        if not start <= movement.occurred_at.strftime("%Y-%m-%d %H:%M:%S.%f") < end:
            continue
        if movement.transfer_link_id is None:
            continue
        if movement.type == "Ingreso":
            transfers_in += movement.amount
        elif movement.type == "Transferencia":
            transfers_out -= movement.amount
    transfers = _r2(transfers_in + transfers_out)
    others = _r2((closing - opening) - summary["balance"] - transfers)
    return {
        "saldoInicial": _r2(opening),
        "resultado": summary["balance"],
        "transferenciasEntrantes": _r2(transfers_in),
        "transferenciasSalientes": _r2(transfers_out),
        "transferencias": transfers,
        "otros": others,
        "saldoFinal": _r2(closing),
    }


def monthly_expense_section(currency: str, movements: list[Movement], month: str) -> dict:
    previous = shift_ym(month, -1)
    concepts: dict[str, dict[str | None, list[float]]] = {}
    for movement in movements:
        movement_month = _month_of(movement)
        if movement_month not in (month, previous):
            continue
        amount = expense_amount(movement)
        if amount == 0:
            continue
        index = 0 if movement_month == month else 1
        values = concepts.setdefault(movement.concept, {}).setdefault(movement.subconcept or None, [0.0, 0.0])
        values[index] += amount
    current = _summary(movements, month)
    previous_summary = _summary(movements, previous)
    evolution = [
        {"month": shift_ym(month, offset), **_summary(movements, shift_ym(month, offset))}
        for offset in range(-5, 1)
    ]
    return {
        "currency": currency,
        "month": month,
        "previous": previous,
        "totals": [_r2(sum(values[0] for details in concepts.values() for values in details.values())),
                   _r2(sum(values[1] for details in concepts.values() for values in details.values()))],
        "concepts": concepts,
        "summary": current,
        "previousSummary": previous_summary,
        "evolution": evolution,
        "reconciliation": _reconciliation(movements, month, current),
    }
