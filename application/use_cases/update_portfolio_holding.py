from dataclasses import replace

from domain.exceptions import InvalidAmountError, PortfolioHoldingNotFoundError
from domain.services.holding_amounts import EXECUTION_DECIMALS
from domain.services.ledger import LedgerService

from .atomic import atomic_write
from .holding_sale import parse_sale_date, record_holding_sale
from .shared import clean_text, optional_non_negative_number


class UpdatePortfolioHoldingUseCase:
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

        updated = holding
        if "closePrice" in data:
            close_price = optional_non_negative_number(data["closePrice"], "Precio de cierre inválido", EXECUTION_DECIMALS)
            if close_price is None and holding.close_price_usd is not None:
                raise InvalidAmountError("Un lote vendido debe conservar su precio de cierre")
            updated = replace(updated, close_price_usd=close_price)
        if "saleCommission" in data:
            commission = optional_non_negative_number(
                data["saleCommission"], "Comisión de venta inválida", EXECUTION_DECIMALS,
            ) or 0
            updated = replace(updated, sale_commission=commission)
        if "currentPrice" in data:
            price = optional_non_negative_number(data["currentPrice"], "Precio actual inválido")
            updated = replace(updated, current_price_usd=price)
        if "note" in data:
            updated = replace(updated, note=clean_text(data["note"]) or None)

        sale_date = parse_sale_date(data) if data.get("fecha") else None
        sale_changed = (
            updated.close_price_usd != holding.close_price_usd
            or updated.sale_commission != holding.sale_commission
        )
        if updated.close_price_usd is None and (updated.sale_commission or sale_date is not None):
            raise InvalidAmountError("Introduce el precio de cierre para registrar la venta")

        result = {
            "ok": True, "closePrice": updated.close_price_usd, "note": updated.note,
            "currentPrice": updated.current_price_usd, "saleCommission": updated.sale_commission,
        }
        if updated.close_price_usd is not None and (sale_changed or sale_date is not None):
            movements = list(self.repository.load(account_id))
            result["proceeds"] = record_holding_sale(movements, updated, sale_date, recalculate_proceeds=sale_changed)
            movements.sort(key=lambda m: m.occurred_at)
            self.repository.save_holdings_and_movements(
                account_id, [updated], self.ledger.recalculate_balances(movements),
            )
        elif updated != holding:
            self.repository.update_portfolio_holding(updated)
        return result
