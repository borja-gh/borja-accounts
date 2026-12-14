from .atomic import atomic_write

from domain.exceptions import (
    InvalidMovementIndexError,
    MovementNotFoundError,
    ProtectedInitialBalanceError,
)
from domain.services.ledger import LedgerService

from .shared import parse_fecha, parse_total


class EditMovementUseCase:
    def __init__(self, repository, ledger: LedgerService):
        self.repository = repository
        self.ledger = ledger

    @atomic_write
    def execute(self, account_id: str, data: dict) -> float:
        try:
            idx = int(data["idx"])
        except (KeyError, TypeError, ValueError):
            raise InvalidMovementIndexError("Índice de movimiento inválido")

        tipo = data.get("tipo", "")
        concepto = (data.get("concepto") or "").strip()
        subconcept = (data.get("subconcepto") or "").strip() or None
        total = parse_total(data)

        movements = self.repository.load(account_id)
        if idx < 0 or idx >= len(movements):
            raise MovementNotFoundError("Movimiento no encontrado")

        objetivo = movements[idx]
        if objetivo.type == "Saldo Inicial":
            raise ProtectedInitialBalanceError("No se puede editar el saldo inicial")
        tipo_original = objetivo.type

        account = self.repository.get_account(account_id)
        self.ledger.validate_type_and_concept(
            account.kind, movements, tipo, concepto, subconcept, exclude_id=objetivo.id,
        )

        recurrente = objetivo.recurrente if tipo == "Gasto" and concepto == objetivo.concept and objetivo.type == "Gasto" else next(
            (
                m.recurrente for m in movements
                if m.id != objetivo.id and tipo == "Gasto" and m.type == tipo and m.concept == concepto
            ),
            False,
        )

        objetivo.type = tipo
        objetivo.concept = concepto
        objetivo.amount = total
        objetivo.recurrente = recurrente if tipo == "Gasto" else False
        if "subconcepto" in data:
            objetivo.subconcept = subconcept
        elif tipo != tipo_original:
            objetivo.subconcept = None
        if data.get("fecha"):
            objetivo.occurred_at = parse_fecha(data)
        movements = sorted(movements, key=lambda m: m.occurred_at)
        movements = self.ledger.recalculate_balances(movements)
        self.repository.save(account_id, movements)

        return movements[-1].balance
