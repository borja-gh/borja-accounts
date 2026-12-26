from .agent_schema import (
    AGENT_AUDIT_SCHEMA, AGENT_GRANTS_SCHEMA, AGENT_SCHEMA, MOVEMENT_VERSION_UPDATE_TRIGGER,
)
from .expense_exports import EXPENSE_EXPORT_SCHEMA, migrate_expense_exports


def _table_sql(conn, name):
    row = conn.execute("SELECT sql FROM sqlite_master WHERE type = 'table' AND name = ?", (name,)).fetchone()
    return row[0] if row else ""


def _migrate_agent_grants(conn):
    # El CHECK de bases creadas antes de la ampliación de permisos no admite
    # los permisos nuevos (incluido transfers:delete).
    if "transfers:delete" in _table_sql(conn, "agent_grants"):
        return
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.execute("ALTER TABLE agent_grants RENAME TO agent_grants_legacy")
        conn.executescript(AGENT_GRANTS_SCHEMA)
        conn.execute(
            "INSERT INTO agent_grants (token_id, account_id, permission) "
            "SELECT token_id, account_id, permission FROM agent_grants_legacy"
        )
        conn.execute("DROP TABLE agent_grants_legacy")
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def _migrate_agent_audit(conn):
    if "resource_type" in _table_sql(conn, "agent_audit"):
        return
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.execute("ALTER TABLE agent_audit RENAME TO agent_audit_legacy")
        conn.executescript(AGENT_AUDIT_SCHEMA)
        conn.execute(
            "INSERT INTO agent_audit (id, token_id, account_id, resource_type, resource_id, movement_id, "
            "operation, occurred_at, changed_fields_json) "
            "SELECT id, token_id, account_id, 'movement', movement_id, movement_id, operation, "
            "occurred_at, changed_fields_json FROM agent_audit_legacy"
        )
        conn.execute("DROP TABLE agent_audit_legacy")
    finally:
        conn.execute("PRAGMA foreign_keys = ON")

CASH_BUDGETS_SCHEMA = """
CREATE TABLE IF NOT EXISTS cash_budgets (
    id INTEGER PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES accounts(id),
    period_type TEXT NOT NULL CHECK (period_type IN ('month', 'year')),
    year INTEGER NOT NULL,
    month INTEGER NOT NULL DEFAULT 0,
    amount REAL NOT NULL CHECK (amount >= 0),
    currency TEXT NOT NULL CHECK (currency IN ('EUR', 'USD')),
    CHECK (
        (period_type = 'month' AND month BETWEEN 1 AND 12)
        OR
        (period_type = 'year' AND month = 0)
    ),
    UNIQUE(account_id, period_type, year, month, currency)
)
"""

SCHEMA = """
CREATE TABLE IF NOT EXISTS accounts (
    id TEXT NOT NULL PRIMARY KEY,
    name TEXT NOT NULL,
    kind TEXT NOT NULL CHECK (kind IN ('CASH', 'INVESTMENT')),
    currency TEXT NOT NULL DEFAULT 'EUR'
);

-- SQLite: "PRIMARY KEY" en una columna no-INTEGER NO implica NOT NULL (solo
-- INTEGER PRIMARY KEY, alias del rowid, lo hace). Se declara explícito para
-- que un id NULL viole la restricción en vez de insertarse silenciosamente.
CREATE TABLE IF NOT EXISTS movements (
    id TEXT NOT NULL PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES accounts(id),
    occurred_at TEXT NOT NULL,
    type TEXT NOT NULL,
    concept TEXT NOT NULL,
    amount REAL NOT NULL,
    balance REAL NOT NULL,
    -- Inert legacy column: per-concept expense recurrence was removed from
    -- the product. Kept (DEFAULT 0) so existing databases stay untouched.
    recurrente INTEGER NOT NULL DEFAULT 0 CHECK (recurrente IN (0, 1)),
    subconcept TEXT,
    currency TEXT NOT NULL DEFAULT 'EUR' CHECK (currency IN ('EUR', 'USD'))
);

CREATE INDEX IF NOT EXISTS idx_movements_account ON movements(account_id);

-- Una fila por aportación real (una fila de un CSV de carteras/), no por
-- cartera -- una cartera puede recibir varias aportaciones sucesivas al
-- mismo ticker sin cerrarse. close_price_usd se rellena a mano al vender.
-- current_price_usd (ALTER más abajo) es precio de mercado bajo demanda
-- (POST .../refresh-prices, yfinance), no un stream en vivo; ver
-- docs/ARCHITECTURE.md §1. El CREATE TABLE histórico no declara esa
-- columna: ensure_schema() la añade si falta.
CREATE TABLE IF NOT EXISTS portfolio_holdings (
    id INTEGER PRIMARY KEY,
    account_id TEXT NOT NULL REFERENCES accounts(id),
    portfolio TEXT NOT NULL,
    ticker TEXT NOT NULL,
    company TEXT NOT NULL,
    shares REAL NOT NULL,
    price_usd REAL NOT NULL,
    capital_usd REAL NOT NULL,
    fee_usd REAL,
    buy_commission REAL NOT NULL DEFAULT 0 CHECK (buy_commission >= 0),
    sale_commission REAL NOT NULL DEFAULT 0 CHECK (sale_commission >= 0),
    contributed_at TEXT NOT NULL,
    source_file TEXT NOT NULL,
    close_price_usd REAL,
    note TEXT,
    currency TEXT NOT NULL DEFAULT 'EUR' CHECK (currency IN ('EUR', 'USD'))
);

CREATE INDEX IF NOT EXISTS idx_portfolio_holdings_account ON portfolio_holdings(account_id);

""" + CASH_BUDGETS_SCHEMA + ";\n"

def ensure_schema(conn):
    conn.executescript("BEGIN IMMEDIATE;\n" + SCHEMA + AGENT_SCHEMA + EXPENSE_EXPORT_SCHEMA)
    columns = {row[1] for row in conn.execute("PRAGMA table_info(accounts)")}
    if "cash_override" in columns:
        # Snapshot manual de efectivo, sustituido por el Saldo derivado del
        # ledger (ver build_investment_ledger) -- ya no se lee ni escribe.
        conn.execute("ALTER TABLE accounts DROP COLUMN cash_override")
    if "theme" not in columns:
        conn.execute("ALTER TABLE accounts ADD COLUMN theme TEXT")
    if "visible_panels" not in columns:
        conn.execute("ALTER TABLE accounts ADD COLUMN visible_panels TEXT")
    if "currency_origin" not in columns:
        conn.execute("ALTER TABLE accounts ADD COLUMN currency_origin TEXT CHECK (currency_origin IN ('EUR', 'USD'))")
    if "second_currency_used" not in columns:
        conn.execute("ALTER TABLE accounts ADD COLUMN second_currency_used INTEGER NOT NULL DEFAULT 0 CHECK (second_currency_used IN (0, 1))")
    movement_columns = {row[1] for row in conn.execute("PRAGMA table_info(movements)")}
    if "exchange_rate" not in movement_columns:
        conn.execute("ALTER TABLE movements ADD COLUMN exchange_rate REAL")
    holding_columns = {row[1] for row in conn.execute("PRAGMA table_info(portfolio_holdings)")}
    if "close_price_usd" not in holding_columns:
        conn.execute("ALTER TABLE portfolio_holdings ADD COLUMN close_price_usd REAL")
    if "note" not in holding_columns:
        conn.execute("ALTER TABLE portfolio_holdings ADD COLUMN note TEXT")
    if "current_price_usd" not in holding_columns:
        conn.execute("ALTER TABLE portfolio_holdings ADD COLUMN current_price_usd REAL")
    for column in ("buy_commission", "sale_commission"):
        if column not in holding_columns:
            conn.execute(f"ALTER TABLE portfolio_holdings ADD COLUMN {column} REAL NOT NULL DEFAULT 0 CHECK ({column} >= 0)")
    if "transfer_link_id" not in movement_columns:
        conn.execute("ALTER TABLE movements ADD COLUMN transfer_link_id TEXT")
    if "subconcept" not in movement_columns:
        conn.execute("ALTER TABLE movements ADD COLUMN subconcept TEXT")
    if "currency" not in movement_columns:
        # Backfilling the existing denomination changes neither the movement nor its ETag.
        conn.execute("DROP TRIGGER agent_movement_update_version")
        conn.execute("ALTER TABLE movements ADD COLUMN currency TEXT NOT NULL DEFAULT 'EUR' CHECK (currency IN ('EUR', 'USD'))")
        conn.execute(
            "UPDATE movements SET currency = (SELECT currency FROM accounts WHERE id = movements.account_id)"
        )
        conn.execute(MOVEMENT_VERSION_UPDATE_TRIGGER)
    if "currency" not in holding_columns:
        conn.execute("ALTER TABLE portfolio_holdings ADD COLUMN currency TEXT NOT NULL DEFAULT 'EUR' CHECK (currency IN ('EUR', 'USD'))")
        conn.execute(
            "UPDATE portfolio_holdings SET currency = (SELECT currency FROM accounts WHERE id = portfolio_holdings.account_id)"
        )
    budget_columns = {row[1] for row in conn.execute("PRAGMA table_info(cash_budgets)")}
    if "currency" not in budget_columns:
        conn.execute("ALTER TABLE cash_budgets RENAME TO cash_budgets_legacy")
        conn.execute(CASH_BUDGETS_SCHEMA)
        conn.execute(
            "INSERT INTO cash_budgets (id, account_id, period_type, year, month, amount, currency) "
            "SELECT b.id, b.account_id, b.period_type, b.year, b.month, b.amount, a.currency "
            "FROM cash_budgets_legacy b JOIN accounts a ON a.id = b.account_id"
        )
        conn.execute("DROP TABLE cash_budgets_legacy")
    conn.execute("CREATE INDEX IF NOT EXISTS idx_cash_budgets_account ON cash_budgets(account_id)")
    _migrate_agent_grants(conn)
    _migrate_agent_audit(conn)
    migrate_expense_exports(conn)
    conn.commit()
