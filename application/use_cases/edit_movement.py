from dataclasses import replace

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

        movements = self.repository.load(account_id)
        if idx < 0 or idx >= len(movements):
            raise MovementNotFoundError("Movimiento no encontrado")

        objetivo = movements[idx]
        if objetivo.type == "Saldo Inicial":
            raise ProtectedInitialBalanceError("No se puede editar el saldo inicial")
        tipo = data.get("tipo", objetivo.type)
        total = parse_total({"tipo": tipo, "total": data.get("total", objetivo.amount)})
        sub = data.get("subconcepto", objetivo.subconcept)
        edited = replace(
            objetivo,
            type=tipo,
            concept=(data["concepto"] or "").strip() if "concepto" in data else objetivo.concept,
            subconcept=(sub or "").strip() or None if "subconcepto" in data else sub,
            amount=total,
            occurred_at=parse_fecha(data) if data.get("fecha") else objetivo.occurred_at,
        )
        account = self.repository.get_account(account_id)
        self.ledger.validate_edit(account.kind, movements, objetivo, edited)
        movements[idx] = edited
        movements = sorted(movements, key=lambda m: m.occurred_at)
        movements = self.ledger.recalculate_balances(movements)
        self.repository.save(account_id, movements)

        return movements[-1].balance
