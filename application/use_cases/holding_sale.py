import pandas as pd

from domain.entities import Movement, PortfolioHolding
from domain.exceptions import InvalidDateError
from domain.services.holding_amounts import sale_proceeds
from domain.services.portfolio_holdings import holding_sale_concept

from .shared import parse_fecha


def parse_sale_date(data: dict):
    sale_at = parse_fecha(data)
    if pd.isna(sale_at) or sale_at.tzinfo is not None:
        raise InvalidDateError("Introduce una fecha de venta local válida")
    return sale_at


def record_holding_sale(
    movements: list[Movement], holding: PortfolioHolding, close_at, *, recalculate_proceeds: bool,
) -> float:
    concept = holding_sale_concept(holding)
    invested = next(
        (m for m in movements if m.type == "Inversión" and m.concept == concept and m.currency == holding.currency),
        None,
    )
    returned = next(
        (m for m in movements if m.type == "Inversión_r" and m.concept == concept and m.currency == holding.currency),
        None,
    )
    buy_at = invested.occurred_at if invested else pd.Timestamp(holding.contributed_at)
    sale_at = close_at
    if sale_at is None:
        sale_at = returned.occurred_at if returned else pd.Timestamp.now()
    if sale_at < buy_at:
        raise InvalidDateError("La fecha de venta debe ser igual o posterior a la de compra")

    proceeds = (
        sale_proceeds(holding.shares, holding.close_price_usd, holding.sale_commission)
        if recalculate_proceeds or returned is None else returned.amount
    )
    if invested is None:
        movements.append(Movement(
            account_id=holding.account_id, occurred_at=buy_at, type="Inversión",
            concept=concept, amount=holding.capital_usd, currency=holding.currency,
        ))
    if returned is None:
        movements.append(Movement(
            account_id=holding.account_id, occurred_at=sale_at, type="Inversión_r",
            concept=concept, amount=proceeds, currency=holding.currency,
        ))
    else:
        returned.amount = proceeds
        returned.occurred_at = sale_at
    return proceeds
