from .atomic import atomic_write

import math
import uuid

from domain.entities import Movement
from domain.exceptions import InvalidTransferError
from domain.services.currencies import latest_balance, resolve_currency
from domain.services.ledger import LedgerService

from .shared import parse_fecha, parse_total


def _parse_exchange_rate(data: dict) -> float | None:
    raw = data.get("exchangeRate")
    if raw is None or raw == "":
        return None
    try:
        rate = float(raw)
    except (TypeError, ValueError):
        raise InvalidTransferError("Tipo de cambio inválido")
    if not math.isfinite(rate) or rate <= 0:
        raise InvalidTransferError("El tipo de cambio debe ser mayor que cero")
    return rate


class TransferBetweenAccountsUseCase:
    def __init__(self, repository, ledger: LedgerService, known_accounts):
        self.repository = repository
        self.ledger = ledger
        self.known_accounts = known_accounts

    @atomic_write
    def execute(self, data: dict) -> tuple[float, float]:
        origen = data.get("origen", "")
        destino = data.get("destino", "")
        if origen not in self.known_accounts or destino not in self.known_accounts:
            raise InvalidTransferError("Cuentas inválidas")

        total = parse_total(data)
        fecha = parse_fecha(data)

        cuenta_origen = self.repository.get_account(origen)
        cuenta_destino = self.repository.get_account(destino)
        currency_from = resolve_currency(cuenta_origen.currency, data.get("originCurrency"))
        currency_to = resolve_currency(cuenta_destino.currency, data.get("destinationCurrency"))
        if origen == destino and currency_from == currency_to:
            raise InvalidTransferError("Elige otro destino o una divisa distinta en la cuenta mixta")

        if currency_from != currency_to:
            exchange_rate = _parse_exchange_rate(data)
            if exchange_rate is None:
                raise InvalidTransferError(
                    f"Introduce el tipo de cambio {currency_from}→{currency_to}"
                )
            total_destino = round(total * exchange_rate, 2)
            if not math.isfinite(total_destino):
                raise InvalidTransferError("Importe de destino inválido")
            if total_destino == 0:
                raise InvalidTransferError("El importe de destino redondea a cero")
        else:
            exchange_rate = None
            total_destino = total

        # Prepara ambas listas completas antes de escribir ninguna — es la
        # única propiedad de atomicidad que tiene el adapter CSV.
        link_id = uuid.uuid4()
        subconcept = (data.get("subconcepto") or "").strip() or None
        movs_o = self.repository.load(origen)
        nuevo_o = Movement(account_id=origen, occurred_at=fecha, type="Transferencia",
                            concept=f"A {destino.upper()}", amount=total, exchange_rate=exchange_rate,
                            transfer_link_id=link_id, subconcept=subconcept, currency=currency_from)
        nuevo_d = Movement(account_id=destino, occurred_at=fecha, type="Ingreso",
                            concept=f"Desde {origen.upper()}", amount=total_destino, exchange_rate=exchange_rate,
                            transfer_link_id=link_id, subconcept=subconcept, currency=currency_to)
        if origen == destino:
            rows = self.ledger.recalculate_balances(sorted(movs_o + [nuevo_o, nuevo_d], key=lambda m: m.occurred_at))
            self.repository.save(origen, rows)
            return latest_balance(rows, currency_from), latest_balance(rows, currency_to)

        movs_o = self.ledger.recalculate_balances(sorted(movs_o + [nuevo_o], key=lambda m: m.occurred_at))
        movs_d = self.repository.load(destino)
        movs_d = self.ledger.recalculate_balances(sorted(movs_d + [nuevo_d], key=lambda m: m.occurred_at))

        self.repository.save(origen, movs_o)
        self.repository.save(destino, movs_d)

        return latest_balance(movs_o, currency_from), latest_balance(movs_d, currency_to)
