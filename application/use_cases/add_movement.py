from .atomic import atomic_write

from domain.entities import Movement
from domain.services.currencies import in_currency, latest_balance, resolve_currency
from domain.services.ledger import LedgerService

from .shared import parse_fecha, parse_total


class AddMovementUseCase:
    def __init__(self, repository, ledger: LedgerService):
        self.repository = repository
        self.ledger = ledger

    @atomic_write
    def execute(self, account_id: str, data: dict) -> dict:
        tipo = data.get("tipo", "")
        concepto = (data.get("concepto") or "").strip()
        subconcept = (data.get("subconcepto") or "").strip() or None
        total = parse_total(data)
        fecha = parse_fecha(data)

        account = self.repository.get_account(account_id)
        currency = resolve_currency(account.currency, data.get("currency"))
        movements = self.repository.load(account_id)
        matching_currency = in_currency(movements, currency)
        self.ledger.validate_type_and_concept(account.kind, matching_currency, tipo, concepto, subconcept)

        matching_expenses = [m for m in matching_currency if tipo == "Gasto" and m.type == tipo and m.concept == concepto]
        concepto_nuevo = tipo == "Gasto" and not matching_expenses
        nuevo = Movement(
            account_id=account_id, occurred_at=fecha, type=tipo, concept=concepto,
            amount=total, subconcept=subconcept, currency=currency,
        )
        movements = sorted(movements + [nuevo], key=lambda m: m.occurred_at)
        movements = self.ledger.recalculate_balances(movements)
        self.repository.save(account_id, movements)

        return {"saldo": latest_balance(movements, currency), "conceptoNuevo": concepto_nuevo}
