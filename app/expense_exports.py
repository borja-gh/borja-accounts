from fastapi import APIRouter
from pydantic import BaseModel

from application.use_cases.monthly_expense_exports import MonthlyExpenseExports
from infrastructure.expense_export_csv import render_extract_csv
from infrastructure.expense_export_pdf import publish_expense_pdf, render_expense_pdf, resolve_export_folder
from infrastructure.expense_export_publish import ensure_export_directory, publish_export_file
from infrastructure.persistence.sqlite.expense_exports import SQLiteExpenseExportStore


class FolderSettings(BaseModel):
    folder: str


class ExportMonth(BaseModel):
    month: str
    regenerate: bool = False


def create_expense_exports_router(repository, reference_now, run):
    router = APIRouter(prefix="/api/accounts/{cuenta}/expense-exports")
    exports = MonthlyExpenseExports(
        repository, SQLiteExpenseExportStore(repository), resolve_export_folder, render_expense_pdf,
        publish_expense_pdf, render_extract_csv, publish_export_file, ensure_export_directory,
    )

    @router.get("")
    def status(cuenta: str):
        result, error = run(exports.status, cuenta, reference_now())
        return error if error is not None else result

    @router.put("")
    def configure(cuenta: str, settings: FolderSettings):
        result, error = run(exports.configure, cuenta, settings.folder, reference_now())
        return error if error is not None else result

    @router.post("")
    def export(cuenta: str, body: ExportMonth):
        result, error = run(exports.export, cuenta, body.month, reference_now(), body.regenerate)
        return error if error is not None else result

    return router
