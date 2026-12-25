from domain.entities import Account
from domain.services.currencies import CURRENCIES, MIXED


def second_currency(account: Account) -> str | None:
    if account.currency != MIXED or account.currency_origin not in CURRENCIES:
        return None
    return next(currency for currency in CURRENCIES if currency != account.currency_origin)


def reversion_block(account: Account, movements, holdings, budgets) -> str | None:
    if account.currency != MIXED:
        return None
    if account.currency_origin not in CURRENCIES:
        return "La cuenta es mixta desde su alta o su origen no es comprobable; la reversión no está disponible."
    second = second_currency(account)
    if account.second_currency_used:
        return f"La segunda moneda ({second}) ya se ha utilizado en la cuenta y ese uso es irreversible."
    if any(movement.currency == second for movement in movements):
        return f"La cuenta ya tiene movimientos en {second}."
    if any(holding.currency == second for holding in holdings):
        return f"La cuenta ya tiene holdings en {second}."
    if any(budget.currency == second for budget in budgets):
        return f"La cuenta ya tiene presupuestos en {second}."
    return None


def revert_to(account: Account, movements, holdings, budgets) -> str | None:
    if account.currency != MIXED or reversion_block(account, movements, holdings, budgets) is not None:
        return None
    return account.currency_origin
