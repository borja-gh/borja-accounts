"""
Adapter CSV del puerto MovementRepository. Traducción literal de
cargar()/guardar() (app.py original): mismo formato de fecha
(%Y-%m-%d %H:%M:%S.%f), misma escritura atómica (tempfile + os.replace),
mismo mergesort estable.

No es el store de la app (eso es SQLiteMovementRepository). Sigue en el
árbol porque scripts/migrate_csv_to_sqlite.py y tests/scenario.py lo usan
para leer los CSV de fixture/import.

Movement.id se genera en memoria al cargar (uuid4), nunca se escribe al
CSV: la identidad estable entre procesos vive en movements.id de SQLite.
"""
import os
import tempfile
import uuid

import pandas as pd

from domain.entities import Movement
from domain.services.currencies import MIXED, resolve_currency

ARCHIVOS = {
    "cash1": "cash1.csv",
    "investment1": "investment1.csv",
}


class AccountDataNotFoundError(Exception):
    pass


class AccountDataReadError(Exception):
    pass


class CSVMovementRepository:
    def __init__(self, archivos: dict[str, str] = ARCHIVOS):
        self.archivos = archivos

    def load(self, account_id: str, account_currency: str | None = None) -> list[Movement]:
        try:
            df = pd.read_csv(self.archivos[account_id])
        except FileNotFoundError:
            raise AccountDataNotFoundError(f"CSV de {account_id} no encontrado")
        except Exception as e:
            raise AccountDataReadError(f"Error leyendo datos: {e}")

        df["Fecha"] = pd.to_datetime(df["Fecha"], format="mixed")
        df["Total"] = pd.to_numeric(df["Total"], errors="coerce")
        df["Saldo"] = pd.to_numeric(df["Saldo"], errors="coerce")
        df = df.sort_values("Fecha", kind="mergesort").reset_index(drop=True)

        movements = []
        for row in df.to_dict(orient="records"):
            currency = row.get("Moneda")
            currency = str(currency).strip() if pd.notna(currency) else None
            link = row.get("TransferLinkId")
            rate = row.get("ExchangeRate")
            movements.append(Movement(
                id=uuid.uuid4(),
                account_id=account_id,
                occurred_at=row["Fecha"],
                type=row["Tipo"],
                concept=row["Concepto"],
                amount=float(row["Total"]),
                balance=float(row["Saldo"]),
                subconcept=(str(row["Subconcepto"]).strip() or None)
                if "Subconcepto" in row and pd.notna(row["Subconcepto"]) else None,
                currency=resolve_currency(account_currency, currency) if account_currency else currency,
                transfer_link_id=uuid.UUID(link) if pd.notna(link) else None,
                exchange_rate=float(rate) if pd.notna(rate) else None,
            ))
        return movements

    def save(self, account_id: str, movements: list[Movement], account_currency: str | None = None) -> None:
        rows = [{
            "Fecha": m.occurred_at.strftime("%Y-%m-%d %H:%M:%S.%f"),
            "Tipo": m.type,
            "Concepto": m.concept,
            "Subconcepto": m.subconcept,
            "Total": m.amount,
            "Saldo": m.balance,
        } for m in movements]
        df = pd.DataFrame(rows, columns=["Fecha", "Tipo", "Concepto", "Subconcepto", "Total", "Saldo"])
        if account_currency == MIXED:
            df["Moneda"] = [resolve_currency(account_currency, m.currency) for m in movements]
        elif account_currency is None and any(m.currency for m in movements):
            df["Moneda"] = [m.currency for m in movements]
        if any(m.transfer_link_id or m.exchange_rate is not None for m in movements):
            df["TransferLinkId"] = [m.transfer_link_id for m in movements]
            df["ExchangeRate"] = [m.exchange_rate for m in movements]

        ruta = self.archivos[account_id]
        with tempfile.NamedTemporaryFile("w", encoding="utf-8", delete=False,
                                         dir=os.path.dirname(os.path.abspath(ruta)), suffix=".tmp") as f:
            try:
                df.to_csv(f, index=False)
                f.flush()
                os.replace(f.name, ruta)
            finally:
                if os.path.exists(f.name):
                    os.unlink(f.name)
