from domain.entities import Account
from domain.exceptions import InvalidAccountError
from domain.services.currencies import MIXED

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

        account.theme = theme
        if "currency" in data:
            if data["currency"] != MIXED:
                raise InvalidAccountError("El cambio de divisa solo admite convertir la cuenta a mixta")
            account.currency = MIXED
        self.repository.update_account(account)
        return account
