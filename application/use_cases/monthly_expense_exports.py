import re
from datetime import datetime
from hashlib import sha256
from pathlib import PurePath
from uuid import uuid4

from domain.exceptions import ExpenseExportError, ExpenseExportUnavailable
from domain.services.calendar import month_key
from domain.services.currencies import CURRENCIES, MIXED, in_currency
from domain.services.monthly_expenses import monthly_expense_section
from domain.services.period_filter import months_between, shift_ym
from domain.value_objects import AccountKind


class MonthlyExpenseExports:
    def __init__(self, repository, store, resolve_folder, render_pdf, publish_pdf):
        self.repository = repository
        self.store = store
        self.resolve_folder = resolve_folder
        self.render_pdf = render_pdf
        self.publish_pdf = publish_pdf

    def _cash_account(self, account_id):
        account = self.repository.get_account(account_id)
        if account.kind != AccountKind.CASH:
            raise ExpenseExportError("La exportación de gastos solo está disponible para cuentas CASH")
        return account

    @staticmethod
    def _last_closed(reference: datetime) -> str:
        return month_key(reference.astimezone(), -1)

    def status(self, account_id: str, reference: datetime) -> dict:
        with self.store.transaction(write=False):
            self._cash_account(account_id)
            settings = self.store.settings(account_id)
            if settings is None:
                return {"folder": None, "firstMonth": None, "pending": [], "history": []}
            folder, first_month = settings
            history = self.store.history(account_id)
        completed = {item.month for item in history}
        last_closed = self._last_closed(reference)
        pending = [
            month for offset in range(months_between(first_month, last_closed))
            if (month := shift_ym(last_closed, -offset)) not in completed
        ]
        return {
            "folder": folder, "firstMonth": first_month, "pending": pending,
            "history": [
                {"month": item.month, "version": item.version, "path": item.path, "exportedAt": item.exported_at}
                for item in history
            ],
        }

    def configure(self, account_id: str, folder: str, reference: datetime) -> dict:
        with self.store.transaction():
            self._cash_account(account_id)
            self.store.configure(account_id, self.resolve_folder(folder), self._last_closed(reference))
        return self.status(account_id, reference)

    def export(self, account_id: str, month: str, reference: datetime, regenerate: bool = False) -> dict:
        if not re.fullmatch(r"[0-9]{4}-(0[1-9]|1[0-2])", month):
            raise ExpenseExportError("Mes inválido. Usa el formato AAAA-MM")

        with self.store.transaction():
            account = self._cash_account(account_id)
            settings = self.store.settings(account_id)
            if settings is None:
                raise ExpenseExportError("Configura una carpeta antes de exportar")
            folder, first_month = settings
            if not first_month <= month <= self._last_closed(reference):
                raise ExpenseExportError("Selecciona un mes cerrado dentro del periodo de seguimiento")
            pending = self.store.pending(account_id, month)
            if pending is not None:
                item = pending
            elif self.store.latest(account_id, month) is not None and not regenerate:
                return self.status(account_id, reference)
            else:
                self.resolve_folder(folder)
                slug = re.sub(r"[^a-z0-9-]", "-", account_id.lower())[:48].strip("-") or "cuenta"
                identity = sha256(account_id.encode()).hexdigest()[:16]
                version = self.store.next_version(account_id, month)
                suffix = "" if version == 1 else f"-v{version}"
                path = str(PurePath(folder) / f"gastos-{slug}-{identity}-{month}{suffix}.pdf")
                movements = self.repository.load(account_id)
                currencies = CURRENCIES if account.currency == MIXED else (account.currency,)
                sections = [
                    monthly_expense_section(currency, in_currency(movements, currency), month)
                    for currency in currencies
                ]
                pdf = self.render_pdf(account.name, month, shift_ym(month, -1), sections, str(uuid4()))
                self.store.prepare(account_id, month, version, path, pdf)
                item = self.store.pending(account_id, month)

        # A committed copy identifies this exact PDF if publication succeeds but SQLite cannot record it.
        failure = None
        with self.store.transaction():
            if item is None or item.pdf is None:
                raise ExpenseExportError("No se pudo completar la exportación. Vuelve a intentarlo")
            try:
                self.publish_pdf(item.path, item.pdf)
            except ExpenseExportError as exc:
                self.store.discard(account_id, month, item.version)
                failure = exc
            except OSError as exc:
                raise ExpenseExportUnavailable(
                    "No se pudo comprobar el PDF. Comprueba que la carpeta original está disponible y vuelve a intentarlo"
                ) from exc
            else:
                self.store.complete(account_id, month, item.version, reference.isoformat())
        if failure is not None:
            raise failure
        return self.status(account_id, reference)
