"""
Adapter SQLite del puerto MovementRepository (mismo puerto que
infrastructure/persistence/csv/repository.py). Es el store activo de la
app; el adapter CSV queda para import one-off y el harness de tests.

`db_path` es un argumento obligatorio, sin default: un valor por defecto
aquí facilitaría que un harness o script mal configurado abriera sin
darse cuenta la base de datos real en vez de una de prueba.
"""
import json
import sqlite3
import uuid
from contextlib import contextmanager
from threading import local

import pandas as pd

from domain.entities import Account, CashBudget, Movement, PortfolioHolding
from domain.exceptions import (
    AccountNotFoundError,
    CashBudgetNotFoundError,
    PortfolioHoldingNotFoundError,
)
from domain.services.currencies import resolve_currency
from domain.value_objects import AccountKind

from .schema import ensure_schema
from .transfer_links import backfill_transfer_links

_DATE_FORMAT = "%Y-%m-%d %H:%M:%S.%f"


class SQLiteMovementRepository:
    def __init__(self, db_path: str):
        self.db_path = db_path
        self._local = local()
        with self._connect() as conn:
            ensure_schema(conn)
        with self.transaction() as conn:
            backfill_transfer_links(conn)

    @contextmanager
    def _connect(self):
        active = getattr(self._local, "connection", None)
        if active is not None:
            yield active
            return
        conn = sqlite3.connect(self.db_path, isolation_level=None, timeout=30)
        conn.execute("PRAGMA foreign_keys = ON")
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    @contextmanager
    def transaction(self, *, write=True, legacy_transfer_backfill=True):
        if getattr(self._local, "connection", None) is not None:
            yield self._local.connection
            return
        with self._connect() as conn:
            if not write:
                conn.execute("PRAGMA query_only = ON")
            conn.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            self._local.connection = conn
            self._local.legacy_transfer_backfill = legacy_transfer_backfill
            try:
                yield conn
            except BaseException:
                conn.rollback()
                raise
            else:
                conn.commit()
            finally:
                self._local.connection = None
                self._local.legacy_transfer_backfill = True

    def _backfill_transfer_links(self, conn):
        if self._local.legacy_transfer_backfill:
            backfill_transfer_links(conn)

    def load(self, account_id: str) -> list[Movement]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, account_id, occurred_at, type, concept, amount, balance, "
                "exchange_rate, transfer_link_id, subconcept, currency "
                "FROM movements WHERE account_id = ? ORDER BY occurred_at, rowid",
                (account_id,),
            ).fetchall()
        return [
            Movement(
                id=uuid.UUID(r[0]),
                account_id=r[1],
                occurred_at=pd.Timestamp(r[2]),
                type=r[3],
                concept=r[4],
                amount=r[5],
                balance=r[6],
                exchange_rate=r[7],
                transfer_link_id=uuid.UUID(r[8]) if r[8] else None,
                subconcept=r[9], currency=r[10],
            )
            for r in rows
        ]

    def load_movement_versions(self, account_id: str) -> dict[str, int]:
        with self._connect() as conn:
            return dict(conn.execute(
                "SELECT movements.id, versions.version FROM movements "
                "JOIN agent_movement_versions AS versions ON versions.movement_id = movements.id "
                "WHERE movements.account_id = ?",
                (account_id,),
            ))

    def save(self, account_id: str, movements: list[Movement]) -> None:
        with self.transaction() as conn:
            self._replace_movements(conn, account_id, movements)
            self._backfill_transfer_links(conn)

    @staticmethod
    def _mark_second_currency_used(conn, account_id: str, currencies) -> None:
        row = conn.execute(
            "SELECT currency, currency_origin, second_currency_used FROM accounts WHERE id = ?",
            (account_id,),
        ).fetchone()
        if row is None or row[0] != "MIXED" or row[1] is None or row[2]:
            return
        if any(currency != row[1] for currency in currencies if currency is not None):
            conn.execute(
                "UPDATE accounts SET second_currency_used = 1 WHERE id = ? AND second_currency_used = 0",
                (account_id,),
            )

    @staticmethod
    def _replace_movements(conn, account_id: str, movements: list[Movement]) -> None:
        currency = conn.execute("SELECT currency FROM accounts WHERE id = ?", (account_id,)).fetchone()[0]
        conn.execute("DELETE FROM movements WHERE account_id = ?", (account_id,))
        rows = [
            (
                str(m.id), m.account_id, m.occurred_at.strftime(_DATE_FORMAT),
                m.type, m.concept, m.amount, m.balance, m.exchange_rate,
                str(m.transfer_link_id) if m.transfer_link_id else None,
                m.subconcept, resolve_currency(currency, m.currency),
            )
            for m in movements
        ]
        conn.executemany(
            "INSERT INTO movements (id, account_id, occurred_at, type, concept, amount, balance, "
            "exchange_rate, transfer_link_id, subconcept, currency) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
            rows,
        )
        SQLiteMovementRepository._mark_second_currency_used(conn, account_id, [row[-1] for row in rows])

    def list_accounts(self) -> list[Account]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, name, kind, currency, theme, visible_panels, currency_origin, second_currency_used "
                "FROM accounts ORDER BY rowid"
            ).fetchall()
        return [
            Account(
                id=r[0], name=r[1], kind=AccountKind(r[2]), currency=r[3], theme=r[4],
                visible_panels=json.loads(r[5]) if r[5] else None,
                currency_origin=r[6], second_currency_used=bool(r[7]),
            )
            for r in rows
        ]

    def get_account(self, account_id: str) -> Account:
        with self._connect() as conn:
            row = conn.execute(
                "SELECT id, name, kind, currency, theme, visible_panels, currency_origin, second_currency_used "
                "FROM accounts WHERE id = ?",
                (account_id,),
            ).fetchone()
        if row is None:
            raise AccountNotFoundError(f"Cuenta '{account_id}' no encontrada")
        return Account(
            id=row[0], name=row[1], kind=AccountKind(row[2]), currency=row[3], theme=row[4],
            visible_panels=json.loads(row[5]) if row[5] else None,
            currency_origin=row[6], second_currency_used=bool(row[7]),
        )

    def list_portfolio_holdings(self, account_id: str) -> list[PortfolioHolding]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, account_id, portfolio, ticker, company, shares, price_usd, "
                "capital_usd, fee_usd, contributed_at, source_file, close_price_usd, note, current_price_usd, currency, "
                "buy_commission, sale_commission "
                "FROM portfolio_holdings WHERE account_id = ? ORDER BY contributed_at, id",
                (account_id,),
            ).fetchall()
        return [
            PortfolioHolding(
                id=r[0], account_id=r[1], portfolio=r[2], ticker=r[3], company=r[4],
                shares=r[5], price_usd=r[6], capital_usd=r[7], fee_usd=r[8],
                contributed_at=r[9], source_file=r[10], close_price_usd=r[11], note=r[12],
                current_price_usd=r[13], currency=r[14], buy_commission=r[15], sale_commission=r[16],
            )
            for r in rows
        ]

    def replace_portfolio_holdings(self, account_id: str, holdings: list[PortfolioHolding]) -> None:
        """Reimporta las holdings de una cuenta (p.ej. tras actualizar los
        CSV de origen). close_price_usd/note son datos editados a mano
        desde la UI -- no vienen del CSV -- así que se preservan por
        (portfolio, ticker, contributed_at) entre el borrado y la
        reinserción, para que un reimport no los destruya."""
        with self.transaction() as conn:
            currency = self.get_account(account_id).currency
            existing = conn.execute(
                "SELECT portfolio, ticker, contributed_at, currency, close_price_usd, note, current_price_usd, buy_commission, sale_commission "
                "FROM portfolio_holdings WHERE account_id = ?",
                (account_id,),
            ).fetchall()
            preserved = {r[:4]: r[4:] for r in existing}
            conn.execute("DELETE FROM portfolio_holdings WHERE account_id = ?", (account_id,))
            conn.executemany(
                "INSERT INTO portfolio_holdings "
                "(account_id, portfolio, ticker, company, shares, price_usd, capital_usd, fee_usd, "
                "contributed_at, source_file, close_price_usd, note, current_price_usd, currency, buy_commission, sale_commission) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                [
                    (
                        h.account_id, h.portfolio, h.ticker, h.company, h.shares,
                        h.price_usd, h.capital_usd, h.fee_usd, h.contributed_at, h.source_file,
                        *preserved.get(
                            (h.portfolio, h.ticker, h.contributed_at, resolve_currency(currency, h.currency)),
                            (h.close_price_usd, h.note, h.current_price_usd, h.buy_commission, h.sale_commission),
                        )[:3],
                        resolve_currency(currency, h.currency),
                        *preserved.get(
                            (h.portfolio, h.ticker, h.contributed_at, resolve_currency(currency, h.currency)),
                            (h.close_price_usd, h.note, h.current_price_usd, h.buy_commission, h.sale_commission),
                        )[3:],
                    )
                    for h in holdings
                ],
            )
            self._mark_second_currency_used(conn, account_id, [resolve_currency(currency, h.currency) for h in holdings])

    def add_portfolio_holding(self, holding: PortfolioHolding) -> int:
        """Inserta un lote nuevo (alta desde la UI) y devuelve su id."""
        with self.transaction() as conn:
            currency = resolve_currency(self.get_account(holding.account_id).currency, holding.currency)
            cur = conn.execute(
                "INSERT INTO portfolio_holdings "
                "(account_id, portfolio, ticker, company, shares, price_usd, capital_usd, fee_usd, "
                "contributed_at, source_file, close_price_usd, note, current_price_usd, currency, buy_commission, sale_commission) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    holding.account_id, holding.portfolio, holding.ticker, holding.company,
                    holding.shares, holding.price_usd, holding.capital_usd, holding.fee_usd,
                    holding.contributed_at, holding.source_file, holding.close_price_usd,
                    holding.note, holding.current_price_usd, currency,
                    holding.buy_commission, holding.sale_commission,
                ),
            )
            self._mark_second_currency_used(conn, holding.account_id, [currency])
            return int(cur.lastrowid)

    def update_portfolio_holding(self, holding: PortfolioHolding) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE portfolio_holdings SET note = ?, current_price_usd = ? WHERE id = ? AND account_id = ?",
                (holding.note, holding.current_price_usd, holding.id, holding.account_id),
            )

    def save_holdings_and_movements(self, account_id: str, holdings: list[PortfolioHolding],
                                    movements: list[Movement]) -> None:
        with self.transaction() as conn:
            for h in holdings:
                updated = conn.execute(
                    "UPDATE portfolio_holdings SET portfolio = ?, ticker = ?, company = ?, shares = ?, "
                    "price_usd = ?, capital_usd = ?, fee_usd = ?, contributed_at = ?, current_price_usd = ?, "
                    "buy_commission = ?, sale_commission = ?, close_price_usd = ?, note = ? "
                    "WHERE id = ? AND account_id = ?",
                    (h.portfolio, h.ticker, h.company, h.shares, h.price_usd, h.capital_usd,
                     h.fee_usd, h.contributed_at, h.current_price_usd, h.buy_commission, h.sale_commission,
                     h.close_price_usd, h.note, h.id, account_id),
                )
                if updated.rowcount != 1:
                    raise PortfolioHoldingNotFoundError(f"Holding {h.id} no encontrada en '{account_id}'")
            self._mark_second_currency_used(conn, account_id, [h.currency for h in holdings])
            self._replace_movements(conn, account_id, movements)
            self._backfill_transfer_links(conn)

    def update_holdings_current_prices(self, updates: dict[int, float]) -> None:
        """Upsert en batch de current_price_usd -- una única transacción
        (usado por RefreshHoldingPricesUseCase tras consultar yfinance)."""
        with self.transaction() as conn:
            conn.executemany(
                "UPDATE portfolio_holdings SET current_price_usd = ? WHERE id = ?",
                [(price, holding_id) for holding_id, price in updates.items()],
            )

    def update_account(self, account: Account) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE accounts SET currency = ?, theme = ?, currency_origin = ?, second_currency_used = ? WHERE id = ?",
                (account.currency, account.theme, account.currency_origin,
                 int(account.second_currency_used), account.id),
            )

    def update_account_view(self, account_id: str, visible_panels: list[str]) -> None:
        with self._connect() as conn:
            conn.execute(
                "UPDATE accounts SET visible_panels = ? WHERE id = ?",
                (json.dumps(visible_panels), account_id),
            )

    @staticmethod
    def _cash_budget(row) -> CashBudget:
        return CashBudget(
            id=int(row[0]), account_id=row[1], period_type=row[2], year=int(row[3]),
            month=int(row[4]), amount=float(row[5]), currency=row[6],
        )

    def list_cash_budgets(self, account_id: str) -> list[CashBudget]:
        with self._connect() as conn:
            rows = conn.execute(
                "SELECT id, account_id, period_type, year, month, amount, currency "
                "FROM cash_budgets WHERE account_id = ? "
                "ORDER BY year DESC, month DESC, period_type, id DESC",
                (account_id,),
            ).fetchall()
        return [self._cash_budget(row) for row in rows]

    def get_cash_budget(self, account_id: str, period_type: str, year: int, month: int,
                        currency: str | None = None) -> CashBudget | None:
        with self.transaction(write=False) as conn:
            currency = resolve_currency(self.get_account(account_id).currency, currency)
            row = conn.execute(
                "SELECT id, account_id, period_type, year, month, amount, currency "
                "FROM cash_budgets WHERE account_id = ? AND period_type = ? AND year = ? AND month = ? AND currency = ?",
                (account_id, period_type, year, month, currency),
            ).fetchone()
        return None if row is None else self._cash_budget(row)

    def upsert_cash_budget(self, account_id: str, period_type: str, year: int, month: int, amount: float,
                           currency: str | None = None) -> CashBudget:
        with self.transaction() as conn:
            currency = resolve_currency(self.get_account(account_id).currency, currency)
            conn.execute(
                "INSERT INTO cash_budgets (account_id, period_type, year, month, amount, currency) "
                "VALUES (?, ?, ?, ?, ?, ?) "
                "ON CONFLICT(account_id, period_type, year, month, currency) DO UPDATE SET amount = excluded.amount",
                (account_id, period_type, year, month, amount, currency),
            )
            self._mark_second_currency_used(conn, account_id, [currency])
            return self.get_cash_budget(account_id, period_type, year, month, currency)

    def delete_cash_budget(self, account_id: str, budget_id: int) -> None:
        with self._connect() as conn:
            cur = conn.execute(
                "DELETE FROM cash_budgets WHERE id = ? AND account_id = ?",
                (budget_id, account_id),
            )
            if cur.rowcount == 0:
                raise CashBudgetNotFoundError(f"Presupuesto {budget_id} no encontrado")

    def delete_account(self, account_id: str) -> None:
        with self.transaction() as conn:
            conn.execute("DELETE FROM portfolio_holdings WHERE account_id = ?", (account_id,))
            conn.execute("DELETE FROM movements WHERE account_id = ?", (account_id,))
            conn.execute("DELETE FROM cash_budgets WHERE account_id = ?", (account_id,))
            conn.execute("DELETE FROM accounts WHERE id = ?", (account_id,))

    def create_account(self, account: Account, initial_movement: Movement | None = None) -> None:
        """Da de alta la cuenta y, si se pasa, su movimiento de saldo
        inicial -- en una única transacción, para no dejar una cuenta
        huérfana sin su Saldo Inicial si algo falla a mitad de camino."""
        with self.transaction() as conn:
            conn.execute(
                "INSERT INTO accounts (id, name, kind, currency, theme, currency_origin, second_currency_used) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (account.id, account.name, account.kind.value, account.currency, account.theme,
                 account.currency_origin, int(account.second_currency_used)),
            )
            if initial_movement is not None:
                self._replace_movements(conn, account.id, [initial_movement])
