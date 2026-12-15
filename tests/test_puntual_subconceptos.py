import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from application.use_cases.add_movement import AddMovementUseCase
from application.use_cases.create_account import CreateAccountUseCase
from application.use_cases.get_gastos_ranking import GetGastosRankingUseCase
from application.use_cases.puntual_subconceptos import GetPuntualSubconceptosUseCase, SetPuntualSubconceptosUseCase
from domain.exceptions import DomainError
from domain.services.ledger import LedgerService
from infrastructure.persistence.sqlite.repository import SQLiteMovementRepository


@pytest.fixture
def repository():
    fd, db_path = tempfile.mkstemp(suffix=".db")
    os.close(fd)
    os.remove(db_path)
    yield SQLiteMovementRepository(db_path)
    os.remove(db_path)


@pytest.fixture
def ledger():
    return LedgerService()


def _account_with_subconceptos(repository, ledger):
    account = CreateAccountUseCase(repository, ledger).execute(
        {"name": "Cash", "kind": "CASH", "currency": "EUR", "initialBalance": 1000}
    )
    add = AddMovementUseCase(repository, ledger)
    add.execute(account.id, {"tipo": "Gasto", "concepto": "Concierto", "total": 80, "fecha": "2026-10-10", "subconcepto": "Casa Pepa"})
    add.execute(account.id, {"tipo": "Gasto", "concepto": "Concierto", "total": 40, "fecha": "2026-11-10", "subconcepto": "Salú"})
    add.execute(account.id, {"tipo": "Devolución", "concepto": "Concierto", "total": 10, "fecha": "2026-11-12", "subconcepto": "Casa Pepa"})
    add.execute(account.id, {"tipo": "Transferencia", "concepto": "A otra", "total": 100, "fecha": "2026-11-15", "subconcepto": "Invisible"})
    return account


def test_catalogo_devuelve_subconceptos_de_gasto_y_devolucion_con_su_marca(repository, ledger):
    account = _account_with_subconceptos(repository, ledger)
    result = GetPuntualSubconceptosUseCase(repository).execute(account.id)
    assert result == {"subconceptos": [
        {"concepto": "Concierto", "subconcepto": "Casa Pepa", "puntual": False},
        {"concepto": "Concierto", "subconcepto": "Salú", "puntual": False},
    ]}


def test_set_reemplaza_el_conjunto_y_el_ranking_oculta_lo_puntual(repository, ledger):
    account = _account_with_subconceptos(repository, ledger)
    result = SetPuntualSubconceptosUseCase(repository).execute(
        account.id, {"subconceptos": [["Concierto", "Casa Pepa"], ["Concierto", "Salú"], ["Concierto", "Casa Pepa"]]}
    )
    assert result == {"ok": True, "puntualSubconceptos": [["Concierto", "Casa Pepa"], ["Concierto", "Salú"]]}

    ranking = GetGastosRankingUseCase(repository).execute(account.id, "all", None, _reference(), "total")["ranking"]
    assert ranking["entries"][0]["desglose"] == []
    assert ranking["puntualSubconceptos"] == [["Concierto", "Casa Pepa"], ["Concierto", "Salú"]]

    SetPuntualSubconceptosUseCase(repository).execute(account.id, {"subconceptos": []})
    assert GetPuntualSubconceptosUseCase(repository).execute(account.id)["subconceptos"][0]["puntual"] is False


def test_set_rechaza_pares_invalidos(repository, ledger):
    account = _account_with_subconceptos(repository, ledger)
    for body in ({"subconceptos": "Casa Pepa"}, {"subconceptos": [["Concierto"]]},
                 {"subconceptos": [["Concierto", ""]]}, {"otro": 1}):
        with pytest.raises(DomainError):
            SetPuntualSubconceptosUseCase(repository).execute(account.id, body)


def _reference():
    from datetime import datetime, timezone
    return datetime(2026, 12, 15, tzinfo=timezone.utc)
