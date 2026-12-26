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
    version INTEGER NOT NULL DEFAULT 1,
    path TEXT NOT NULL,
    pdf BLOB,
    csv_path TEXT,
    csv BLOB,
    exported_at TEXT,
    CHECK ((pdf IS NULL) != (exported_at IS NULL)),
    PRIMARY KEY (account_id, month, version)
);
"""

EXPENSE_EXPORTS_NEW_TABLE = """
CREATE TABLE expense_exports_new (
    account_id TEXT NOT NULL REFERENCES expense_export_settings(account_id) ON DELETE CASCADE,
    month TEXT NOT NULL,
    version INTEGER NOT NULL DEFAULT 1,
    path TEXT NOT NULL,
    pdf BLOB,
    csv_path TEXT,
    csv BLOB,
    exported_at TEXT,
    CHECK ((pdf IS NULL) != (exported_at IS NULL)),
    PRIMARY KEY (account_id, month, version)
)
"""

_EXPECTED_COLUMNS = {"account_id", "month", "version", "path", "pdf", "csv_path", "csv", "exported_at"}


def migrate_expense_exports(conn) -> None:
    columns = {row[1] for row in conn.execute("PRAGMA table_info(expense_exports)")}
    if not columns or columns == _EXPECTED_COLUMNS:
        return
    conn.execute(EXPENSE_EXPORTS_NEW_TABLE)
    source = ", ".join(
        name if name in columns else ("1" if name == "version" else "NULL")
        for name in ("account_id", "month", "version", "path", "pdf", "csv_path", "csv", "exported_at")
    )
    conn.execute(
        "INSERT INTO expense_exports_new "
        "(account_id, month, version, path, pdf, csv_path, csv, exported_at) "
        f"SELECT {source} FROM expense_exports"
    )
    conn.execute("DROP TABLE expense_exports")
    conn.execute("ALTER TABLE expense_exports_new RENAME TO expense_exports")


@dataclass(frozen=True)
class ExpenseExport:
    month: str
    path: str
    pdf: bytes | None
    exported_at: str | None
    version: int = 1
    csv_path: str | None = None
    csv: bytes | None = None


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
                "SELECT month, path, pdf, exported_at, version, csv_path, csv FROM expense_exports "
                "WHERE account_id = ? AND exported_at IS NOT NULL ORDER BY month DESC, version DESC",
                (account_id,),
            ).fetchall()
        return [ExpenseExport(*row) for row in rows]

    def latest(self, account_id: str, month: str) -> ExpenseExport | None:
        with self.transaction(write=False) as conn:
            row = conn.execute(
                "SELECT month, path, pdf, exported_at, version, csv_path, csv FROM expense_exports "
                "WHERE account_id = ? AND month = ? AND exported_at IS NOT NULL ORDER BY version DESC LIMIT 1",
                (account_id, month),
            ).fetchone()
        return ExpenseExport(*row) if row else None

    def pending(self, account_id: str, month: str) -> ExpenseExport | None:
        with self.transaction(write=False) as conn:
            row = conn.execute(
                "SELECT month, path, pdf, exported_at, version, csv_path, csv FROM expense_exports "
                "WHERE account_id = ? AND month = ? AND exported_at IS NULL ORDER BY version DESC LIMIT 1",
                (account_id, month),
            ).fetchone()
        return ExpenseExport(*row) if row else None

    def next_version(self, account_id: str, month: str) -> int:
        with self.transaction(write=False) as conn:
            row = conn.execute(
                "SELECT COALESCE(MAX(version), 0) FROM expense_exports WHERE account_id = ? AND month = ?",
                (account_id, month),
            ).fetchone()
        return int(row[0]) + 1

    def prepare(self, account_id: str, month: str, version: int, path: str, pdf: bytes, csv_path: str, csv: bytes) -> None:
        with self.transaction() as conn:
            conn.execute(
                "INSERT INTO expense_exports (account_id, month, version, path, pdf, csv_path, csv) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (account_id, month, version, path, pdf, csv_path, csv),
            )

    def complete(self, account_id: str, month: str, version: int, exported_at: str) -> None:
        with self.transaction() as conn:
            conn.execute(
                "UPDATE expense_exports SET pdf = NULL, csv = NULL, exported_at = ? "
                "WHERE account_id = ? AND month = ? AND version = ?",
                (exported_at, account_id, month, version),
            )

    def discard(self, account_id: str, month: str, version: int) -> None:
        with self.transaction() as conn:
            conn.execute(
                "DELETE FROM expense_exports WHERE account_id = ? AND month = ? AND version = ? AND exported_at IS NULL",
                (account_id, month, version),
            )
