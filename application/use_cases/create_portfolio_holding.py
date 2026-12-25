from .atomic import atomic_write

from dataclasses import replace

from domain.entities import Movement, PortfolioHolding
from domain.exceptions import InsufficientCashError, InvalidAccountError, InvalidAmountError
from domain.services.currencies import in_currency, resolve_currency
from domain.services.holding_amounts import EXECUTION_DECIMALS, resolve_new_amounts
from domain.services.ledger import LedgerService
from domain.services.portfolio_holdings import (
    build_investment_ledger,
    compute_open_investment_summary,
    holding_sale_concept,
)
from domain.value_objects import AccountKind

from .shared import clean_text, optional_non_negative_number, optional_positive_number, parse_fecha


def available_cash(movements, holdings, ledger: LedgerService, account_id: str) -> float:
    """Caja = Saldo a coste − capital en lotes abiertos. Comprar no mueve
    el saldo; despliega caja hacia «En carteras»."""
    combined = build_investment_ledger(account_id, movements, holdings, ledger) if holdings else movements
    saldo = combined[-1].balance if combined else 0.0
    deployed = compute_open_investment_summary(movements, holdings).capital_usd
    return round(float(saldo) - deployed, 2)


class CreatePortfolioHoldingUseCase:
    """Alta de un lote desde la UI. Persiste la fila y su Inversión a coste
    (no mueve el saldo). Exige caja disponible ≥ capital. Basta con dos de
    títulos, precio medio e invertido: el tercero se deriva."""

    def __init__(self, repository, ledger: LedgerService):
        self.repository = repository
        self.ledger = ledger

    @atomic_write
    def execute(self, account_id: str, data: dict) -> dict:
        account = self.repository.get_account(account_id)
        if account.kind != AccountKind.INVESTMENT:
            raise InvalidAccountError("Solo una cuenta de inversión admite holdings")
        currency = resolve_currency(account.currency, data.get("currency"))

        portfolio = clean_text(data.get("portfolio"))
        ticker = clean_text(data.get("ticker")).upper()
        company = clean_text(data.get("company")) or ticker
        if not portfolio:
            raise InvalidAmountError("La cartera no puede estar vacía")
        if not ticker:
            raise InvalidAmountError("El ticker no puede estar vacío")

        buy_commission = optional_non_negative_number(
            data.get("buyCommission"), "Comisión de compra inválida", EXECUTION_DECIMALS,
        ) or 0
        shares, price, capital = resolve_new_amounts(
            optional_positive_number(data.get("shares"), "Número de títulos inválido", 4),
            optional_positive_number(data.get("price"), "Precio inválido", EXECUTION_DECIMALS),
            optional_positive_number(data.get("capital"), "Capital inválido", 2),
            buy_commission,
        )
        fee = optional_non_negative_number(data.get("fee"), "Comisión inválida")

        contributed_at = parse_fecha(data)
        contributed_at_str = contributed_at.strftime("%Y-%m-%d %H:%M:%S")

        movements = list(self.repository.load(account_id))
        holdings = self.repository.list_portfolio_holdings(account_id)
        caja = available_cash(in_currency(movements, currency), in_currency(holdings, currency), self.ledger, account_id)
        if capital > caja:
            raise InsufficientCashError(
                f"No hay caja suficiente (disponible {caja:.2f}, hace falta {capital:.2f}). "
                "El Saldo ya incluye lo invertido: transfiere o aporta antes de comprar."
            )

        holding = PortfolioHolding(
            id=0, account_id=account_id, portfolio=portfolio, ticker=ticker,
            company=company, shares=shares, price_usd=price, capital_usd=capital,
            fee_usd=fee, contributed_at=contributed_at_str, source_file="ui", currency=currency,
            buy_commission=buy_commission,
        )
        holding_id = self.repository.add_portfolio_holding(holding)
        holding = replace(holding, id=holding_id)

        movements.append(Movement(
            account_id=account_id, occurred_at=contributed_at, type="Inversión",
            concept=holding_sale_concept(holding), amount=capital, currency=currency,
        ))
        movements = sorted(movements, key=lambda m: m.occurred_at)
        movements = self.ledger.recalculate_balances(movements)
        self.repository.save(account_id, movements)

        return {
            "ok": True,
            "id": holding_id,
            "portfolio": portfolio,
            "ticker": ticker,
            "capital": capital,
            "buyCommission": buy_commission,
            "caja": round(caja - capital, 2),
        }
