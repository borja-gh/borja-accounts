from .atomic import atomic_write

from domain.exceptions import (
    InvalidMovementIndexError,
    InvalidTransferError,
    InvalidAmountError,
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
        currency = resolve_currency(account.currency, data.get("currency", objetivo.currency))
        if objetivo.transfer_link_id is not None:
            return self._edit_transfer(movements, objetivo, data, tipo, concepto, total, currency)

        original_currency = objetivo.currency
        original_concept = objetivo.concept
        if currency != original_currency and tipo_original in ("Inversión", "Inversión_r"):
            if any(holding_sale_concept(h) == original_concept for h in self.repository.list_portfolio_holdings(account_id)):
                raise InvalidAmountError("La divisa de un movimiento ligado a un lote se gestiona desde su cartera")

        if "subconcepto" not in data and tipo == tipo_original:
            subconcept = objetivo.subconcept
        self.ledger.validate_type_and_concept(
            account.kind, movements, tipo, concepto, subconcept, exclude_id=objetivo.id, currency=currency,
        )

        objetivo.type = tipo
        objetivo.concept = concepto
        objetivo.amount = total
        objetivo.currency = currency
        if "subconcepto" in data:
            objetivo.subconcept = subconcept
        elif tipo != tipo_original:
            objetivo.subconcept = None
        if data.get("fecha"):
            objetivo.occurred_at = parse_fecha(data)
        if currency != original_currency:
            self._validate_previous_currency(account.kind, movements, tipo_original, original_concept, original_currency)
        movements = sorted(movements, key=lambda m: m.occurred_at)
        movements = self.ledger.recalculate_balances(movements)
        self.repository.save(account_id, movements)

        return latest_balance(movements, currency)

    def _validate_previous_currency(self, kind, movements, original_type, concept, currency):
        dependent_type = {"Gasto": "Devolución", "Inversión": "Inversión_r", "Apuestas": "Apuestas_r"}.get(original_type)
        if dependent_type is None:
            return
        for movement in movements:
            if movement.type == dependent_type and movement.concept == concept and movement.currency == currency:
                self.ledger.validate_type_and_concept(
                    kind, movements, movement.type, concept, movement.subconcept,
                    exclude_id=movement.id, currency=currency,
                )

    def _edit_transfer(self, movements, selected, data, tipo, concepto, total, currency):
        if (tipo, concepto, total, currency) != (selected.type, selected.concept, selected.amount, selected.currency):
            raise InvalidTransferError("Para cambiar el importe, la divisa o las cuentas, borra la transferencia y créala de nuevo")
        legs = [(movements, selected)]
        for account in self.repository.list_accounts():
            rows = movements if account.id == selected.account_id else self.repository.load(account.id)
            for movement in rows:
                if movement.id != selected.id and movement.transfer_link_id == selected.transfer_link_id:
                    legs.append((rows, movement))
        if len(legs) != 2:
            raise InvalidTransferError("No se encuentra la otra pata de la transferencia")

        date = parse_fecha(data) if data.get("fecha") else None
        for _, movement in legs:
            if date is not None:
                movement.occurred_at = date
            if "subconcepto" in data:
                movement.subconcept = (data.get("subconcepto") or "").strip() or None
        by_account = {movement.account_id: rows for rows, movement in legs}
        for account_id, rows in by_account.items():
            rows.sort(key=lambda m: m.occurred_at)
            self.ledger.recalculate_balances(rows)
            self.repository.save(account_id, rows)
        return latest_balance(movements, currency)
