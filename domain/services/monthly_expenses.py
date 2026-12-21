from domain.entities import Movement
from domain.services.expenses import expense_amount
from domain.services.period_filter import shift_ym


def monthly_expense_section(currency: str, movements: list[Movement], month: str) -> dict:
    previous = shift_ym(month, -1)
    concepts: dict[str, dict[str | None, list[float]]] = {}
    totals = [0.0, 0.0]
    for movement in movements:
        if movement.type not in ("Gasto", "Devolución"):
            continue
        movement_month = movement.occurred_at.strftime("%Y-%m")
        if movement_month not in (month, previous):
            continue
        index = 0 if movement_month == month else 1
        amount = expense_amount(movement)
        values = concepts.setdefault(movement.concept, {}).setdefault(movement.subconcept or None, [0.0, 0.0])
        values[index] += amount
        totals[index] += amount

    return {"currency": currency, "totals": totals, "concepts": concepts}
