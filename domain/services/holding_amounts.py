import math
from decimal import Decimal

from domain.exceptions import InvalidAmountError

TOLERANCE_REL = 0.001
TOLERANCE_ABS = 0.01
EXECUTION_DECIMALS = 8

AMOUNTS_REQUIRED_MESSAGE = "Indica dos de estos datos: títulos, precio medio o invertido"
INCONSISTENT_MESSAGE = "Títulos × precio medio + comisión de compra no cuadra con el invertido"


def is_consistent(shares: float, price: float, capital: float, buy_commission: float = 0) -> bool:
    gross = capital - buy_commission
    return gross > 0 and abs(shares * price - gross) <= max(TOLERANCE_ABS, TOLERANCE_REL * gross)


def _gross_purchase(capital: float, buy_commission: float) -> Decimal:
    gross = Decimal(str(capital)) - Decimal(str(buy_commission))
    if gross <= 0:
        raise InvalidAmountError("El invertido debe superar la comisión de compra")
    return gross


def execution_gross(shares: float, price: float) -> Decimal:
    return Decimal(str(shares)) * Decimal(str(price))


def purchase_cost(shares: float, price: float, buy_commission: float) -> float:
    return float(round(execution_gross(shares, price) + Decimal(str(buy_commission)), 2))


def sale_proceeds(shares: float, price: float, sale_commission: float) -> float:
    proceeds = round(execution_gross(shares, price) - Decimal(str(sale_commission)), 2)
    if proceeds < 0:
        raise InvalidAmountError("La comisión de venta no puede superar el importe bruto")
    return float(abs(proceeds))


def allocate_sale_commission(gross_by_lot: dict[int, Decimal], commission: float) -> dict[int, float]:
    fee = Decimal(str(commission)).normalize()
    if fee == 0:
        return dict.fromkeys(gross_by_lot, 0)

    places = max(2, -fee.as_tuple().exponent)
    if places == 2:
        gross_by_lot = {lot_id: round(gross, 2) for lot_id, gross in gross_by_lot.items()}
    total_gross = sum(gross_by_lot.values())
    if fee > total_gross:
        raise InvalidAmountError("La comisión de venta no puede superar el importe bruto")

    unit = Decimal(1).scaleb(-places)
    units = fee / unit
    quotas = {lot_id: divmod(units * gross, total_gross) for lot_id, gross in gross_by_lot.items()}
    remaining = int(units - sum(whole for whole, _ in quotas.values()))
    order = sorted(quotas, key=lambda lot_id: (-quotas[lot_id][1], lot_id))
    rounded_up = set(order[:remaining])
    return {lot_id: float((whole + (lot_id in rounded_up)) * unit) for lot_id, (whole, _) in quotas.items()}


def resolve_new_amounts(shares: float | None, price: float | None,
                        capital: float | None, buy_commission: float = 0) -> tuple[float, float, float]:
    provided = sum(value is not None for value in (shares, price, capital))
    if provided < 2:
        raise InvalidAmountError(AMOUNTS_REQUIRED_MESSAGE)
    if provided == 3:
        if not is_consistent(shares, price, capital, buy_commission):
            raise InvalidAmountError(INCONSISTENT_MESSAGE)
        return shares, price, capital
    if shares is None:
        shares = float(round(_gross_purchase(capital, buy_commission) / Decimal(str(price)), 4))
    elif price is None:
        price = float(round(_gross_purchase(capital, buy_commission) / Decimal(str(shares)), EXECUTION_DECIMALS))
    else:
        capital = purchase_cost(shares, price, buy_commission)
    if shares <= 0 or price <= 0:
        raise InvalidAmountError(INCONSISTENT_MESSAGE)
    return shares, price, capital


def resolve_edited_amounts(stored: tuple[float, float, float],
                           requested: tuple[float | None, float | None, float | None],
                           buy_commission: float = 0, previous_commission: float = 0) -> tuple[float, float, float]:
    """Orden (shares, price, capital). Un campo None significa «no enviado».
    Cambiar títulos o invertido recalcula el precio medio; cambiar el precio
    recalcula el invertido; si cambian los tres, deben cuadrar."""
    changed = {
        index for index, (new, old) in enumerate(zip(requested, stored))
        if new is not None and not math.isclose(new, old, rel_tol=0, abs_tol=1e-9)
    }
    shares, price, capital = (requested[i] if i in changed else stored[i] for i in range(3))
    if 1 not in changed and 2 not in changed and buy_commission != previous_commission:
        old_shares, old_price, _ = stored
        previous_cost = purchase_cost(old_shares, old_price, previous_commission)
        updated_cost = purchase_cost(old_shares, old_price, buy_commission)
        capital = round(capital + (updated_cost - previous_cost), 2)
    if not changed:
        return shares, price, capital

    if 1 not in changed:
        return resolve_new_amounts(shares, None, capital, buy_commission)
    if 2 not in changed:
        return resolve_new_amounts(shares, price, None, buy_commission)
    if 0 not in changed:
        return resolve_new_amounts(None, price, capital, buy_commission)
    return resolve_new_amounts(shares, price, capital, buy_commission)
