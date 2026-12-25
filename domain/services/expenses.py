from dataclasses import replace

from domain.entities import Movement
from domain.value_objects import AccountKind


def is_external_outflow(movement: Movement) -> bool:
    return movement.type == "Transferencia" and movement.transfer_link_id is None


def gross_expense_amount(movement: Movement, kind: AccountKind | None = None) -> float:
    if movement.type == "Gasto":
        return movement.amount
    if is_external_outflow(movement) and kind in (None, AccountKind.CASH):
        return movement.amount
    return 0.0


def refund_amount(movement: Movement) -> float:
    return movement.amount if movement.type == "Devolución" else 0.0


def expense_amount(movement: Movement, kind: AccountKind | None = None) -> float:
    return gross_expense_amount(movement, kind) - refund_amount(movement)


def net_expense_movements(movements: list[Movement], kind: AccountKind | None = None) -> list[Movement]:
    return [
        replace(m, type="Gasto", amount=expense_amount(m, kind))
        if m.type == "Devolución" or (is_external_outflow(m) and kind in (None, AccountKind.CASH))
        else m
        for m in movements
    ]
