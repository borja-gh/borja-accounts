from domain.exceptions import InvalidAccountError

CURRENCIES = ("EUR", "USD")
MIXED = "MIXED"


def resolve_currency(account_currency: str, currency: str | None = None) -> str:
    if account_currency == MIXED:
        if currency not in CURRENCIES:
            raise InvalidAccountError("Elige EUR o USD para esta cuenta mixta")
        return currency
    if currency is not None and currency != account_currency:
        raise InvalidAccountError(f"La cuenta solo admite {account_currency}")
    return account_currency


def in_currency(rows, currency: str):
    return [row for row in rows if row.currency == currency]


def latest_balance(movements, currency: str) -> float:
    return next((m.balance for m in reversed(movements) if m.currency == currency), 0.0)
