from domain.entities import Movement
from domain.services.consolidated_kpi import account_flows, reconcile
from domain.services.expenses import expense_amount
from domain.services.kpi import net_flows
from domain.services.period_filter import month_end_exclusive, month_start, shift_ym
from domain.value_objects import AccountKind


def _r2(value: float) -> float:
    return round(value, 2)


def _month_of(movement: Movement) -> str:
    return movement.occurred_at.strftime("%Y-%m")


def _in_month(month: str):
    return lambda movement: _month_of(movement) == month


def _summary(movements: list[Movement], month: str) -> dict:
    flows = net_flows(movements, _in_month(month), AccountKind.CASH)
    return {
        "ingresos": flows["ingresos"],
        "gastosBrutos": flows["gastosBrutos"],
        "devoluciones": flows["devoluciones"],
        "gastosNetos": flows["gastos"],
        "balance": flows["balance"],
    }


def _reconciliation(movements: list[Movement], month: str, summary: dict) -> dict:
    start, end = month_start(month), month_end_exclusive(month)
    flows = account_flows(AccountKind.CASH, movements, lambda stamp: start <= stamp < end)
    conc = reconcile(AccountKind.CASH, movements, flows, (start, end))
    return {
        "saldoInicial": conc.saldo_inicial,
        "resultado": summary["balance"],
        "transferenciasEntrantes": conc.transferencias_entrantes,
        "transferenciasSalientes": _r2(-conc.transferencias_salientes),
        "transferencias": _r2(conc.transferencias_entrantes - conc.transferencias_salientes),
        "otros": conc.otros,
        "saldoFinal": conc.saldo_final,
    }


def monthly_expense_section(currency: str, movements: list[Movement], month: str) -> dict:
    previous = shift_ym(month, -1)
    concepts: dict[str, dict[str | None, list[float]]] = {}
    for movement in movements:
        movement_month = _month_of(movement)
        if movement_month not in (month, previous):
            continue
        amount = expense_amount(movement, AccountKind.CASH)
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
