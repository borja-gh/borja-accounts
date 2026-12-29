from .atomic import atomic_write

from dataclasses import replace

import pandas as pd

from domain.exceptions import InsufficientCashError, InvalidAmountError, InvalidDateError, PortfolioHoldingNotFoundError
from domain.services.currencies import in_currency
from domain.services.holding_amounts import EXECUTION_DECIMALS, resolve_edited_amounts
from domain.services.ledger import LedgerService
from domain.services.portfolio_holdings import holding_sale_concept

from .create_portfolio_holding import available_cash
from .shared import clean_text, optional_non_negative_number, optional_positive_number, parse_fecha

CLOSED_LOT_MESSAGE = "En un lote vendido, el coste solo se corrige mediante la comisión de compra"


class EditPortfolioHoldingUseCase:
    """Edita la compra de un lote. Para lotes vendidos, la comisión ajusta
    el coste del ledger. Al corregir el ticker se actualizan los conceptos
    de Inversión e Inversión_r que identifican el lote."""

    def __init__(self, repository, ledger: LedgerService):
        self.repository = repository
        self.ledger = ledger

    @atomic_write
    def execute(self, account_id: str, holding_id: int, data: dict) -> dict:
        holdings = self.repository.list_portfolio_holdings(account_id)
        holding = next((h for h in holdings if h.id == holding_id), None)
        if holding is None:
            raise PortfolioHoldingNotFoundError(f"Holding {holding_id} no encontrada en '{account_id}'")
        if "currency" in data and data["currency"] != holding.currency:
            raise InvalidAmountError("La divisa de un lote se fija en la compra")

        ticker = holding.ticker
        if "ticker" in data:
            ticker = clean_text(data["ticker"]).upper()
            if not ticker:
                raise InvalidAmountError("El ticker no puede estar vacío")
        company = holding.company
        if "company" in data:
            company = clean_text(data["company"]) or ticker
        fee = holding.fee_usd
        if "fee" in data:
            fee = optional_non_negative_number(data["fee"], "Comisión inválida")

        buy_commission = holding.buy_commission
        if "buyCommission" in data:
            buy_commission = optional_non_negative_number(
                data["buyCommission"], "Comisión de compra inválida", EXECUTION_DECIMALS,
            ) or 0
        stored = (holding.shares, holding.price_usd, holding.capital_usd)
        requested = (
            optional_positive_number(data.get("shares"), "Número de títulos inválido", 4),
            optional_positive_number(data.get("price"), "Precio inválido", EXECUTION_DECIMALS),
            optional_positive_number(data.get("capital"), "Capital inválido", 2),
        )

        contributed_at = holding.contributed_at
        if "contributedAt" in data:
            if not data["contributedAt"]:
                raise InvalidDateError("Fecha inválida")
            contributed_at = parse_fecha({"fecha": data["contributedAt"]}).strftime("%Y-%m-%d %H:%M:%S")

        date_changed = contributed_at != holding.contributed_at
        is_open = holding.close_price_usd is None
        if not is_open and (date_changed or any(new is not None and new != old for new, old in zip(requested, stored))):
            raise InvalidAmountError(CLOSED_LOT_MESSAGE)
        shares, price, capital = resolve_edited_amounts(stored, requested, buy_commission, holding.buy_commission)

        updated = replace(
            holding,
            ticker=ticker,
            company=company,
            shares=shares,
            price_usd=price,
            capital_usd=capital,
            fee_usd=fee,
            buy_commission=buy_commission,
            contributed_at=contributed_at,
            current_price_usd=None if ticker != holding.ticker else holding.current_price_usd,
        )
        result = {"ok": True, "id": holding_id, "capital": capital, "buyCommission": buy_commission}
        if updated == holding:
            return result

        movements = list(self.repository.load(account_id))
        if is_open and capital > holding.capital_usd:
            caja = available_cash(
                in_currency(movements, holding.currency), in_currency(holdings, holding.currency), self.ledger, account_id,
            )
            delta = round(capital - holding.capital_usd, 2)
            if delta > caja:
                raise InsufficientCashError(
                    f"No hay caja suficiente (disponible {caja:.2f}, hace falta {delta:.2f}). "
                    "El Saldo ya incluye lo invertido: transfiere o aporta antes de ampliar el lote."
                )

        old_concept = holding_sale_concept(holding)
        new_concept = holding_sale_concept(updated)
        for movement in movements:
            if movement.currency != holding.currency or movement.concept != old_concept or movement.type not in ("Inversión", "Inversión_r"):
                continue
            movement.concept = new_concept
            if movement.type == "Inversión":
                if capital != holding.capital_usd:
                    movement.amount = capital
                if date_changed:
                    movement.occurred_at = pd.Timestamp(contributed_at)

        movements = sorted(movements, key=lambda m: m.occurred_at)
        movements = self.ledger.recalculate_balances(movements)
        self.repository.save_holdings_and_movements(account_id, [updated], movements)
        return result
