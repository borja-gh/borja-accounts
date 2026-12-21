from dataclasses import dataclass


EXPENSE_EXPORT_SCHEMA = """
CREATE TABLE IF NOT EXISTS expense_export_settings (
    account_id TEXT NOT NULL PRIMARY KEY REFERENCES accounts(id) ON DELETE CASCADE,
    folder TEXT NOT NULL,
    first_month TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS expense_exports (
    account_id TEXT NOT NULL REFERENCES expense_export_settings(account_id) ON DELETE CASCADE,
    month TEXT NOT NULL,
    path TEXT NOT NULL,
    pdf BLOB,
    exported_at TEXT,
    CHECK ((pdf IS NULL) != (exported_at IS NULL)),
    PRIMARY KEY (account_id, month)
);
"""


@dataclass(frozen=True)
class ExpenseExport:
    month: str
    path: str
    pdf: bytes | None
    exported_at: str | None


class SQLiteExpenseExportStore:
    def __init__(self, repository):
        self.transaction = repository.transaction

    def settings(self, account_id: str) -> tuple[str, str] | None:
        with self.transaction(write=False) as conn:
            return conn.execute(
                "SELECT folder, first_month FROM expense_export_settings WHERE account_id = ?", (account_id,),
            ).fetchone()

    def configure(self, account_id: str, folder: str, first_month: str) -> None:
        with self.transaction() as conn:
            conn.execute(
                "INSERT INTO expense_export_settings (account_id, folder, first_month) VALUES (?, ?, ?) "
                "ON CONFLICT (account_id) DO UPDATE SET folder = excluded.folder",
                (account_id, folder, first_month),
            )

    def history(self, account_id: str) -> list[ExpenseExport]:
        with self.transaction(write=False) as conn:
            rows = conn.execute(
                "SELECT month, path, NULL, exported_at FROM expense_exports "
                "WHERE account_id = ? AND exported_at IS NOT NULL ORDER BY month DESC",
                (account_id,),
            ).fetchall()
        return [ExpenseExport(*row) for row in rows]

    def get(self, account_id: str, month: str) -> ExpenseExport | None:
        with self.transaction(write=False) as conn:
            row = conn.execute(
                "SELECT month, path, pdf, exported_at FROM expense_exports WHERE account_id = ? AND month = ?",
                (account_id, month),
            ).fetchone()
        return ExpenseExport(*row) if row else None

    def prepare(self, account_id: str, month: str, path: str, pdf: bytes) -> None:
        with self.transaction() as conn:
            conn.execute(
                "INSERT INTO expense_exports (account_id, month, path, pdf) VALUES (?, ?, ?, ?)",
                (account_id, month, path, pdf),
            )

    def complete(self, account_id: str, month: str, exported_at: str) -> None:
        with self.transaction() as conn:
            conn.execute(
                "UPDATE expense_exports SET pdf = NULL, exported_at = ? WHERE account_id = ? AND month = ?",
                (exported_at, account_id, month),
            )

    def discard(self, account_id: str, month: str) -> None:
        with self.transaction() as conn:
            conn.execute(
                "DELETE FROM expense_exports WHERE account_id = ? AND month = ? AND exported_at IS NULL",
                (account_id, month),
            )
