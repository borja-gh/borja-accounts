from domain.services.currencies import in_currency, resolve_currency
from domain.services.holding_amounts import sale_proceeds
from domain.services.portfolio_holdings import holding_sale_concept

from .atomic import atomic_read


class ListClosedPortfolioHoldingsUseCase:
    def __init__(self, repository):
        self.repository = repository

    @atomic_read
    def execute(self, account_id: str, currency: str | None = None) -> list[dict]:
        account = self.repository.get_account(account_id)
        currency = resolve_currency(account.currency, currency)
        sales = {
            m.concept: m for m in in_currency(self.repository.load(account_id), currency)
            if m.type == "Inversión_r"
        }
        out = []
        for h in in_currency(self.repository.list_portfolio_holdings(account_id), currency):
            if h.close_price_usd is None:
                continue
            sale = sales.get(holding_sale_concept(h))
            proceeds = sale.amount if sale else sale_proceeds(h.shares, h.close_price_usd, h.sale_commission)
            pnl = round(proceeds - h.capital_usd, 2)
            out.append({
                "id": h.id, "portfolio": h.portfolio, "ticker": h.ticker, "company": h.company,
                "shares": h.shares, "avgPrice": h.price_usd, "capital": round(h.capital_usd, 2),
                "closePrice": h.close_price_usd, "proceeds": proceeds,
                "buyCommission": h.buy_commission, "saleCommission": h.sale_commission,
                "pnl": pnl, "pnlPct": round(pnl / h.capital_usd * 100, 2) if h.capital_usd > 0 else None,
                "contributedAt": h.contributed_at,
                "closedAt": sale.occurred_at.isoformat() if sale else None,
                "currency": h.currency,
            })
        return out
