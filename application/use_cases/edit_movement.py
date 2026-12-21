from dataclasses import replace

from .atomic import atomic_write

from domain.exceptions import (
    InvalidMovementIndexError,
    InvalidMovementTypeError,
    InvalidTransferError,
    MovementNotFoundError,
    ProtectedInitialBalanceError,
)
from domain.services.currencies import latest_balance, resolve_currency
from domain.services.ledger import LedgerService
from domain.services.portfolio_holdings import holding_sale_concept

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
        account = self.repository.get_account(account_id)
        currency = resolve_currency(account.currency, data.get("currency", objetivo.currency))
        tipo = data.get("tipo", objetivo.type)
        total = objetivo.amount
        if "total" in data or tipo != objetivo.type:
            total = parse_total(
                {"tipo": tipo, "total": data.get("total", total)},
                allow_zero=objetivo.transfer_link_id is not None,
            )
        edited = replace(
            objetivo,
            type=tipo,
            concept=(data["concepto"] or "").strip() if "concepto" in data else objetivo.concept,
            subconcept=((data["subconcepto"] or "").strip() or None) if "subconcepto" in data else objetivo.subconcept,
            amount=total,
            occurred_at=parse_fecha(data) if data.get("fecha") else objetivo.occurred_at,
            currency=currency,
        )
        if objetivo.transfer_link_id is not None:
            return self._edit_transfer(movements, objetivo, edited, data)

        investment_keys = {
            (m.currency, m.concept)
            for m in (objetivo, edited) if m.type in ("Inversión", "Inversión_r")
        }
        if investment_keys and any(
            (h.currency, holding_sale_concept(h)) in investment_keys
            for h in self.repository.list_portfolio_holdings(account_id)
        ):
            raise InvalidMovementTypeError("Los movimientos ligados a un lote se gestionan desde su cartera")

        self.ledger.validate_edit(account.kind, movements, objetivo, edited)
        movements[idx] = edited
        movements = sorted(movements, key=lambda m: m.occurred_at)
        movements = self.ledger.recalculate_balances(movements)
        self.repository.save(account_id, movements)

        return latest_balance(movements, currency)

    def _edit_transfer(self, movements, selected, edited, data):
        if (edited.type, edited.concept, edited.amount, edited.currency) != (
            selected.type, selected.concept, selected.amount, selected.currency
        ):
            raise InvalidTransferError("Para cambiar el importe, la divisa, el tipo o las cuentas, borra la transferencia y créala de nuevo")
        legs = [(movements, selected)]
        for account in self.repository.list_accounts():
            rows = movements if account.id == selected.account_id else self.repository.load(account.id)
            for movement in rows:
                if movement.id != selected.id and movement.transfer_link_id == selected.transfer_link_id:
                    legs.append((rows, movement))
        if len(legs) != 2:
            raise InvalidTransferError("No se encuentra la otra pata de la transferencia")

        for _, movement in legs:
            if data.get("fecha"):
                movement.occurred_at = edited.occurred_at
            if "subconcepto" in data:
                movement.subconcept = edited.subconcept
        by_account = {movement.account_id: rows for rows, movement in legs}
        for account_id, rows in by_account.items():
            rows.sort(key=lambda m: m.occurred_at)
            self.ledger.recalculate_balances(rows)
            self.repository.save(account_id, rows)
        return latest_balance(movements, selected.currency)
