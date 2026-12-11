import os
import sys
import tempfile

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from application.use_cases.create_account import CreateAccountUseCase
from application.use_cases.transfer_between_accounts import TransferBetweenAccountsUseCase
from domain.exceptions import InvalidTransferError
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
def accounts(repository):
    ledger = LedgerService()
    create = CreateAccountUseCase(repository, ledger)
    eur_account = create.execute({"name": "Cuenta EUR", "kind": "CASH", "currency": "EUR", "initialBalance": 1000})
    usd_account = create.execute({"name": "Cuenta USD", "kind": "INVESTMENT", "currency": "USD", "initialBalance": 1000})
    eur_account_2 = create.execute({"name": "Cuenta EUR 2", "kind": "CASH", "currency": "EUR", "initialBalance": 500})
    return eur_account, usd_account, eur_account_2


def _use_case(repository, known_accounts):
    return TransferBetweenAccountsUseCase(repository, LedgerService(), known_accounts)


def test_misma_divisa_no_exige_tipo_de_cambio(repository, accounts):
    eur_account, _, eur_account_2 = accounts
    use_case = _use_case(repository, {eur_account.id, eur_account_2.id})
    saldo_origen, saldo_destino = use_case.execute(
        {"origen": eur_account.id, "destino": eur_account_2.id, "total": 100, "fecha": "2026-12-01"}
    )
    assert saldo_origen == 900
    assert saldo_destino == 600
    transfer = next(m for m in repository.load(eur_account_2.id) if m.transfer_link_id is not None)
    assert transfer.amount == 100
    assert transfer.exchange_rate is None


def test_subconcepto_de_transferencia_se_asigna_a_los_dos_movimientos(repository, accounts):
    eur_account, _, eur_account_2 = accounts
    use_case = _use_case(repository, {eur_account.id, eur_account_2.id})
    use_case.execute({
        "origen": eur_account.id, "destino": eur_account_2.id, "total": 100,
        "fecha": "2026-12-01T14:25", "subconcepto": "Ahorro viaje",
    })

    origen = next(m for m in repository.load(eur_account.id) if m.transfer_link_id is not None)
    destino = next(m for m in repository.load(eur_account_2.id) if m.transfer_link_id is not None)
    assert origen.subconcept == destino.subconcept == "Ahorro viaje"
    assert origen.occurred_at.strftime("%Y-%m-%d %H:%M") == "2026-12-01 14:25"


def test_distinta_divisa_sin_tipo_de_cambio_lanza_error(repository, accounts):
    eur_account, usd_account, _ = accounts
    use_case = _use_case(repository, {eur_account.id, usd_account.id})
    with pytest.raises(InvalidTransferError):
        use_case.execute({"origen": eur_account.id, "destino": usd_account.id, "total": 100, "fecha": "2026-12-01"})


def test_distinta_divisa_aplica_conversion_y_persiste_el_rate(repository, accounts):
    eur_account, usd_account, _ = accounts
    use_case = _use_case(repository, {eur_account.id, usd_account.id})
    saldo_origen, saldo_destino = use_case.execute(
        {"origen": eur_account.id, "destino": usd_account.id, "total": 100, "fecha": "2026-12-01", "exchangeRate": 1.1}
    )
    assert saldo_origen == 900
    assert saldo_destino == 1110  # 1000 + 100*1.1

    mov_origen = next(m for m in repository.load(eur_account.id) if m.transfer_link_id is not None)
    mov_destino = next(m for m in repository.load(usd_account.id) if m.transfer_link_id is not None)
    assert mov_origen.amount == 100
    assert mov_origen.exchange_rate == 1.1
    assert mov_destino.amount == 110.0
    assert mov_destino.exchange_rate == 1.1
    assert mov_origen.transfer_link_id is not None
    assert mov_origen.transfer_link_id == mov_destino.transfer_link_id


def test_tipo_de_cambio_invalido_lanza_error(repository, accounts):
    eur_account, usd_account, _ = accounts
    use_case = _use_case(repository, {eur_account.id, usd_account.id})
    with pytest.raises(InvalidTransferError):
        use_case.execute({
            "origen": eur_account.id, "destino": usd_account.id, "total": 100,
            "fecha": "2026-12-01", "exchangeRate": 0,
        })
