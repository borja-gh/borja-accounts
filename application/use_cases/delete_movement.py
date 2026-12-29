from .atomic import atomic_write

from domain.exceptions import ProtectedInitialBalanceError
from domain.exceptions import MovementNotFoundError
from domain.services.currencies import MIXED, latest_balance
from domain.services.ledger import LedgerService


class DeleteMovementUseCase:
    def __init__(self, repository, ledger: LedgerService):
        self.repository = repository
        self.ledger = ledger

    @atomic_write
    def execute(self, account_id: str, idx: int | None = None) -> tuple[dict, float]:
        movements = self.repository.load(account_id)
        idx = len(movements) - 1 if idx is None else idx
        if idx < 0 or idx >= len(movements):
            raise MovementNotFoundError("Movimiento no encontrado")
        if movements[idx].type == "Saldo Inicial":
            raise ProtectedInitialBalanceError("No se puede borrar el saldo inicial")

        ultimo = movements[idx]
        eliminado = {
            "fecha": str(ultimo.occurred_at),
            "tipo": ultimo.type,
            "concepto": ultimo.concept,
            "total": float(ultimo.amount),
        }
        link_id = ultimo.transfer_link_id

        account = self.repository.get_account(account_id)
        if account.currency == MIXED:
            eliminado["currency"] = ultimo.currency
        movements = [
            m for m in movements
            if m.id != ultimo.id and (link_id is None or m.transfer_link_id != link_id)
        ]
        movements = self.ledger.recalculate_balances(movements)
        self.repository.save(account_id, movements)

        if link_id is not None:
            self._delete_counterpart(account_id, link_id)

        return eliminado, latest_balance(movements, ultimo.currency)

    def _delete_counterpart(self, origin_account_id: str, link_id) -> None:
        """La otra pata puede no ser el último movimiento de su cuenta."""
        for account in self.repository.list_accounts():
            if account.id == origin_account_id:
                continue
            other = self.repository.load(account.id)
            kept = [m for m in other if m.transfer_link_id != link_id]
            if len(kept) == len(other):
                continue
            kept = self.ledger.recalculate_balances(kept)
            self.repository.save(account.id, kept)
