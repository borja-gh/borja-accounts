from domain.entities import Account
from domain.exceptions import InvalidAccountError
from domain.services.account_currency import reversion_block
from domain.services.currencies import CURRENCIES, MIXED

from application.use_cases.create_account import _SUPPORTED_THEMES
from .atomic import atomic_write


class UpdateAccountThemeUseCase:
    def __init__(self, repository):
        self.repository = repository

    @atomic_write
    def execute(self, account_id: str, data: dict) -> Account:
        account = self.repository.get_account(account_id)

        theme = data.get("theme", account.theme)
        if theme is not None and theme not in _SUPPORTED_THEMES:
            raise InvalidAccountError(f"Tema '{theme}' no válido")

        if "currency" in data:
            target = data["currency"]
            if target not in (*CURRENCIES, MIXED):
                raise InvalidAccountError(f"Divisa '{target}' no soportada")
            if target != account.currency:
                if account.currency == MIXED and target in CURRENCIES:
                    self._revert(account, target)
                elif account.currency in CURRENCIES and target == MIXED:
                    account.currency_origin = account.currency
                    account.second_currency_used = False
                    account.currency = MIXED
                else:
                    raise InvalidAccountError(
                        "El cambio de divisa solo admite convertir la cuenta a mixta o revertir al origen"
                    )
        account.theme = theme
        self.repository.update_account(account)
        return account

    def _revert(self, account, target):
        if account.currency_origin not in CURRENCIES:
            raise InvalidAccountError(
                "La cuenta es mixta desde su alta o su origen no es comprobable; la reversión no está disponible."
            )
        if target != account.currency_origin:
            raise InvalidAccountError(f"La reversión solo puede volver a la divisa de origen ({account.currency_origin})")
        block = reversion_block(
            account,
            self.repository.load(account.id),
            self.repository.list_portfolio_holdings(account.id),
            self.repository.list_cash_budgets(account.id),
        )
        if block is not None:
            raise InvalidAccountError(block)
        account.currency = target
        account.currency_origin = None
        account.second_currency_used = False
