import re
from datetime import datetime
from pathlib import Path, PurePath
from uuid import uuid4

from domain.exceptions import ExpenseExportError, ExpenseExportUnavailable
from domain.services.calendar import month_key
from domain.services.currencies import CURRENCIES, MIXED, in_currency
from domain.services.monthly_expenses import monthly_expense_section, monthly_extract_entries
from domain.services.period_filter import months_between, shift_ym
from domain.value_objects import AccountKind


class MonthlyExpenseExports:
    def __init__(self, repository, store, resolve_folder, render_pdf, publish_pdf, render_csv, publish_file, ensure_directory):
        self.repository = repository
        self.store = store
        self.resolve_folder = resolve_folder
        self.render_pdf = render_pdf
        self.publish_pdf = publish_pdf
        self.render_csv = render_csv
        self.publish_file = publish_file
        self.ensure_directory = ensure_directory

    def _cash_account(self, account_id):
        account = self.repository.get_account(account_id)
        if account.kind != AccountKind.CASH:
            raise ExpenseExportError("La exportación de gastos solo está disponible para cuentas CASH")
        return account

    @staticmethod
    def _last_closed(reference: datetime) -> str:
        return month_key(reference.astimezone(), -1)

    @staticmethod
    def _visible_name(name: str) -> str:
        sanitized = "".join(
            "-" if char in '/\\:*?"<>|' or ord(char) < 32 or ord(char) == 127 else char
            for char in (name or "")
        )
        sanitized = re.sub(r"\s+", " ", sanitized)
        sanitized = re.sub(r"-+", "-", sanitized).strip(" .-")
        while len(sanitized.encode("utf-8")) > 120:
            sanitized = sanitized[:-1].rstrip(" .-")
        return sanitized or "Cuenta"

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
                {"month": item.month, "version": item.version, "path": item.path,
                 "csvPath": item.csv_path, "exportedAt": item.exported_at}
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
            if pending is not None and pending.pdf is not None and pending.csv is not None:
                item = pending
            else:
                if pending is not None:
                    self.store.discard(account_id, month, pending.version)
                if self.store.latest(account_id, month) is not None and not regenerate:
                    return self.status(account_id, reference)
                self.resolve_folder(folder)
                visible = self._visible_name(account.name)
                version = self.store.next_version(account_id, month)
                suffix = "" if version == 1 else f"-v{version}"
                short_month = f"{month[5:7]}-{month[2:4]}"
                month_dir = PurePath(folder) / short_month
                path = str(month_dir / f"{short_month}-{visible}{suffix}.pdf")
                csv_path = str(month_dir / f"detalle-{visible}{suffix}.csv")
                movements = self.repository.load(account_id)
                currencies = CURRENCIES if account.currency == MIXED else (account.currency,)
                sections = [
                    monthly_expense_section(currency, in_currency(movements, currency), month)
                    for currency in currencies
                ]
                pdf = self.render_pdf(account.name, month, shift_ym(month, -1), sections, str(uuid4()))
                csv_data = self.render_csv(account_id, month, monthly_extract_entries(movements, month))
                self.store.prepare(account_id, month, version, path, pdf, csv_path, csv_data)
                item = self.store.pending(account_id, month)

        failure = None
        with self.store.transaction():
            if item is None or item.pdf is None or item.csv is None or item.csv_path is None:
                raise ExpenseExportError("No se pudo completar la exportación. Vuelve a intentarlo")
            self.ensure_directory(str(Path(item.path).parent))
            created_pdf = created_csv = False
            try:
                created_pdf = self.publish_pdf(item.path, item.pdf)
                created_csv = self.publish_file(item.csv_path, item.csv, prefix=".detalle-")
            except ExpenseExportError as exc:
                if created_csv:
                    Path(item.csv_path).unlink(missing_ok=True)
                if created_pdf:
                    Path(item.path).unlink(missing_ok=True)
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
