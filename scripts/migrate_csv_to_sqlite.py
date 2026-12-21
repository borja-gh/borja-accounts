#!/usr/bin/env python3
"""
Importa CSVs a SQLite (one-off; el store activo ya es SQLite). Uno por cuenta,
nombrado <account_id>.csv -- generalizado para N cuentas CASH + M cuentas
INVESTMENT (ya no asume exactamente openbank.csv/ibkr.csv). Las cuentas
deben existir de antemano en la DB destino (dadas de alta vía POST
/api/accounts, o ya presentes); este script solo importa movimientos, no
crea cuentas.

Reglas de seguridad:
- Se niega a escribir si la cuenta destino ya tiene movimientos en la DB,
  salvo --force.
- Verifica la secuencia completa de cada CSV tras persistir y revierte
  todas las cuentas de la importación ante cualquier discrepancia.
- Una cuenta mixta exige Moneda por fila y recalcula sus saldos nativos.
  Los enlaces explícitos identifican ambas patas incluso entre divisas.
- --dry-run: no escribe nada, solo informa qué haría.
- --csv-dir por defecto es la raíz del repo (ruta absoluta calculada desde
  este script), nunca el cwd del proceso -- una lección de un incidente
  real durante el Bloque 2, ver memoria de proyecto.
- Un CSV cuyo nombre no coincide con ninguna cuenta existente se ignora en
  silencio (puede ser cualquier otro fichero suelto en --csv-dir).

Uso:
    python scripts/migrate_csv_to_sqlite.py --db-path accounts.db --dry-run
    python scripts/migrate_csv_to_sqlite.py --db-path accounts.db
"""
import argparse
import os
import sqlite3
import sys
from collections import defaultdict
from contextlib import closing
from tempfile import TemporaryDirectory

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, REPO_ROOT)

from domain.exceptions import DomainError  # noqa: E402
from domain.services.currencies import MIXED  # noqa: E402
from domain.services.ledger import LedgerService  # noqa: E402
from infrastructure.persistence.csv.repository import CSVMovementRepository  # noqa: E402
from infrastructure.persistence.sqlite.repository import SQLiteMovementRepository  # noqa: E402


def discover_csv_accounts(csv_dir: str, known_account_ids: set[str]) -> dict[str, str]:
    """Mapea account_id -> ruta de CSV, para cada cuenta conocida que tenga
    un <account_id>.csv en csv_dir."""
    found = {}
    for name in os.listdir(csv_dir):
        if not name.endswith(".csv"):
            continue
        account_id = name[:-len(".csv")]
        if account_id in known_account_ids:
            found[account_id] = os.path.join(csv_dir, name)
    return found


def _invariants(movements):
    return [
        (str(m.occurred_at), m.type, m.concept, m.subconcept, m.currency, m.amount, m.balance)
        for m in movements
    ]


def migrate_accounts(csv_repo, sqlite_repo, force, dry_run):
    with sqlite_repo.transaction():
        accounts = {a.id: a for a in sqlite_repo.list_accounts()}
        existing = {account_id: sqlite_repo.load(account_id) for account_id in accounts}
        explicit_links = set()
        imported = {}
        for account_id in csv_repo.archivos:
            account = accounts[account_id]
            previous = existing[account_id]
            if previous and not force:
                raise SystemExit(
                    f"'{account_id}' ya tiene {len(previous)} movimientos en {sqlite_repo.db_path}. "
                    "Usa --force para sobrescribir."
                )
            try:
                rows = csv_repo.load(account_id, account.currency)
                if account.currency == MIXED:
                    ledger = LedgerService()
                    for movement in rows:
                        if movement.type in ("Inversión_r", "Apuestas_r", "Devolución"):
                            ledger.validate_type_and_concept(
                                account.kind, rows, movement.type, movement.concept, movement.subconcept,
                                exclude_id=movement.id, currency=movement.currency,
                            )
                    ledger.recalculate_balances(rows)
            except (DomainError, ValueError) as exc:
                raise SystemExit(f"CSV inválido para '{account_id}': {exc}") from exc
            explicit_links.update(m.transfer_link_id for m in rows if m.transfer_link_id)
            imported[account_id] = rows

        mixed_links = {
            m.transfer_link_id for account_id, rows in existing.items()
            if accounts[account_id].currency == MIXED
            for m in rows if m.transfer_link_id
        }
        affected = {m.transfer_link_id for account_id in imported for m in existing[account_id] if m.transfer_link_id}
        checked_links = explicit_links | (mixed_links & affected)
        pairs = defaultdict(list)
        for rows in (existing | imported).values():
            for movement in rows:
                if movement.transfer_link_id in checked_links:
                    pairs[movement.transfer_link_id].append(movement)
        for link, legs in pairs.items():
            if sorted(m.type for m in legs) != ["Ingreso", "Transferencia"] or (
                legs[0].account_id == legs[1].account_id and legs[0].currency == legs[1].currency
            ):
                raise SystemExit(f"La transferencia {link} requiere dos patas compatibles en los CSV o en SQLite.")

        for account_id, rows in imported.items():
            if not dry_run:
                sqlite_repo.save(account_id, rows)
                if _invariants(sqlite_repo.load(account_id)) != _invariants(rows):
                    raise SystemExit(f"Invariantes no coinciden tras importar '{account_id}'. Se revierte la importación.")

    for account_id, rows in imported.items():
        balances = {m.currency: round(m.balance, 2) for m in rows}
        label = ", ".join(f"{amount:.2f} {currency}" for currency, amount in sorted(balances.items())) or "sin movimientos"
        action = "importaría" if dry_run else "importadas"
        print(f"{account_id}: {action} {len(rows)} filas, saldo final {label}")


def run_import(db_path, csv_dir, force, dry_run):
    repository = SQLiteMovementRepository(db_path)
    known_account_ids = {a.id for a in repository.list_accounts()}
    archivos = discover_csv_accounts(csv_dir, known_account_ids)
    if not archivos:
        raise SystemExit(
            f"Ningún CSV en {csv_dir} corresponde a una cuenta existente "
            f"(cuentas conocidas: {sorted(known_account_ids) or 'ninguna'})"
        )
    migrate_accounts(CSVMovementRepository(archivos), repository, force, dry_run)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db-path", required=True, help="Ruta del fichero SQLite destino")
    parser.add_argument("--csv-dir", default=REPO_ROOT,
                         help="Directorio con un <account_id>.csv por cuenta (default: raíz del repo)")
    parser.add_argument("--force", action="store_true",
                         help="Sobrescribe si la cuenta ya tiene movimientos en la DB")
    parser.add_argument("--dry-run", action="store_true",
                         help="No escribe nada, solo informa")
    args = parser.parse_args()

    if args.dry_run:
        with TemporaryDirectory(prefix="accounts-csv-check-") as directory:
            copy_path = os.path.join(directory, "copy.db")
            if os.path.isfile(args.db_path):
                with closing(sqlite3.connect(args.db_path)) as source, closing(sqlite3.connect(copy_path)) as copy:
                    source.backup(copy)
            run_import(copy_path, args.csv_dir, args.force, dry_run=True)
    else:
        run_import(args.db_path, args.csv_dir, args.force, dry_run=False)


if __name__ == "__main__":
    main()
