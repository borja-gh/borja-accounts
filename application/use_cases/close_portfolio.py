from .atomic import atomic_write

from dataclasses import replace

from domain.exceptions import InvalidAmountError, PortfolioHoldingNotFoundError
from domain.services.currencies import in_currency, resolve_currency
from domain.services.holding_amounts import EXECUTION_DECIMALS, allocate_sale_commission, execution_gross
from domain.services.ledger import LedgerService

from .holding_sale import parse_sale_date, record_holding_sale
from .shared import optional_non_negative_number


class ClosePortfolioUseCase:
    def __init__(self, repository, ledger: LedgerService):
        self.repository = repository
        self.ledger = ledger

    @atomic_write
    def execute(self, account_id: str, data: dict) -> dict:
        portfolio = data.get("portfolio")
        currency = resolve_currency(self.repository.get_account(account_id).currency, data.get("currency"))
        open_holdings = [
            holding for holding in in_currency(self.repository.list_portfolio_holdings(account_id), currency)
            if holding.portfolio == portfolio and holding.close_price_usd is None
        ]
        if not open_holdings:
            raise PortfolioHoldingNotFoundError(f"No hay posiciones abiertas en la cartera '{portfolio}'")

        raw_prices = data.get("prices")
        if not isinstance(raw_prices, list):
            raise InvalidAmountError("Faltan los precios de cierre de la cartera")
        prices = {}
        for item in raw_prices:
            try:
                holding_id = int(item["holdingId"])
                raw_price = item["closePrice"]
            except (KeyError, TypeError, ValueError, OverflowError):
                raise InvalidAmountError("Precio de cierre inválido")
            prices[holding_id] = (
                _parse_close_price(raw_price),
                optional_non_negative_number(
                    item.get("saleCommission"), "Comisión de venta inválida", EXECUTION_DECIMALS,
                ) or 0,
            )

        holding_ids = {holding.id for holding in open_holdings}
        if len(prices) != len(raw_prices) or set(prices) != holding_ids:
            raise InvalidAmountError("Debe incluirse exactamente una cotización para cada posición abierta")
        if not data.get("fecha"):
            raise InvalidAmountError("Introduce la fecha de cierre")
        close_at = parse_sale_date(data)

        self._close_holdings(account_id, open_holdings, prices, close_at)
        return {"ok": True, "portfolio": portfolio, "closed": len(open_holdings)}

    @atomic_write
    def execute_position(self, account_id: str, data: dict) -> dict:
        portfolio = data.get("portfolio")
        ticker = data.get("ticker")
        if not isinstance(portfolio, str) or not portfolio.strip():
            raise InvalidAmountError("Introduce la cartera")
        if not isinstance(ticker, str) or not ticker.strip():
            raise InvalidAmountError("Introduce el ticker")

        portfolio = portfolio.strip()
        ticker = ticker.strip()
        currency = resolve_currency(self.repository.get_account(account_id).currency, data.get("currency"))
        open_holdings = [
            holding for holding in in_currency(self.repository.list_portfolio_holdings(account_id), currency)
            if holding.portfolio == portfolio and holding.ticker == ticker
            and holding.close_price_usd is None
        ]
        if not open_holdings:
            raise PortfolioHoldingNotFoundError(
                f"No hay posiciones abiertas de '{ticker}' en la cartera '{portfolio}'"
            )

        close_price = _parse_close_price(data.get("closePrice"))
        if not data.get("fecha"):
            raise InvalidAmountError("Introduce la fecha de cierre")

        close_at = parse_sale_date(data)
        commission = optional_non_negative_number(
            data.get("saleCommission"), "Comisión de venta inválida", EXECUTION_DECIMALS,
        ) or 0
        allocations = allocate_sale_commission(
            {holding.id: execution_gross(holding.shares, close_price) for holding in open_holdings}, commission,
        )
        prices = {holding.id: (close_price, allocations[holding.id]) for holding in open_holdings}
        self._close_holdings(account_id, open_holdings, prices, close_at)
        return {
            "ok": True,
            "portfolio": portfolio,
            "ticker": ticker,
            "closed": len(open_holdings),
            "shares": round(sum(holding.shares for holding in open_holdings), 8),
        }

    def _close_holdings(self, account_id: str, open_holdings, prices: dict[int, tuple[float, float]], close_at) -> None:
        movements = list(self.repository.load(account_id))
        closed = []
        for holding in open_holdings:
            price, commission = prices[holding.id]
            updated = replace(holding, close_price_usd=price, sale_commission=commission)
            record_holding_sale(movements, updated, close_at, recalculate_proceeds=True)
            closed.append(updated)

        movements.sort(key=lambda movement: movement.occurred_at)
        self.repository.save_holdings_and_movements(account_id, closed, self.ledger.recalculate_balances(movements))


def _parse_close_price(raw) -> float:
    price = optional_non_negative_number(raw, "Precio de cierre inválido", EXECUTION_DECIMALS)
    if price is None:
        raise InvalidAmountError("Precio de cierre inválido")
    return price
