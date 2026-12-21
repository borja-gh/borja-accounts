import sys
from pathlib import Path
from uuid import uuid4

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from domain.entities import Account
from domain.value_objects import AccountKind
from infrastructure.persistence.csv.repository import CSVMovementRepository
from infrastructure.persistence.sqlite.repository import SQLiteMovementRepository
from scripts.migrate_csv_to_sqlite import migrate_accounts, run_import


@pytest.fixture
def repository(tmp_path):
    repo = SQLiteMovementRepository(str(tmp_path / "synthetic.db"))
    repo.create_account(Account(id="source", name="Source", kind=AccountKind.CASH, currency="EUR"))
    repo.create_account(Account(id="destination", name="Destination", kind=AccountKind.CASH, currency="USD"))
    return repo


def _write_transfer_csvs(tmp_path, link, origin_rate="", destination_rate="", received=125):
    header = "Fecha,Tipo,Concepto,Total,Saldo,TransferLinkId,ExchangeRate\n"
    (tmp_path / "source.csv").write_text(
        header + f"2026-07-03,Transferencia,A DESTINATION,100,-100,{link},{origin_rate}\n"
    )
    (tmp_path / "destination.csv").write_text(
        header + f"2026-07-03,Ingreso,Desde SOURCE,{received},{received},{link},{destination_rate}\n"
    )


@pytest.mark.parametrize(("origin_rate", "destination_rate"), [("", ""), ("1.25", ""), ("", "1.25")])
def test_import_keeps_explicit_link_with_missing_exchange_rates(tmp_path, repository, origin_rate, destination_rate):
    link = uuid4()
    received = 123 if not origin_rate and not destination_rate else 125
    _write_transfer_csvs(tmp_path, link, origin_rate, destination_rate, received)

    run_import(repository.db_path, tmp_path, force=False, dry_run=False)

    source, = repository.load("source")
    destination, = repository.load("destination")
    assert source.transfer_link_id == destination.transfer_link_id == link
    assert (source.currency, source.exchange_rate, source.amount) == ("EUR", float(origin_rate) if origin_rate else None, 100)
    assert (destination.currency, destination.exchange_rate, destination.amount) == (
        "USD", float(destination_rate) if destination_rate else None, received,
    )


def test_import_matches_the_transfer_conversion_rounding(tmp_path, repository):
    _write_transfer_csvs(tmp_path, uuid4(), "1.234567", "1.234567", received=123.46)

    run_import(repository.db_path, tmp_path, force=False, dry_run=False)

    destination, = repository.load("destination")
    assert destination.amount == 123.46


@pytest.mark.parametrize(
    ("origin_rate", "destination_rate", "received", "error"),
    [
        ("1.20", "0.75", 75, "tipos de cambio incompatibles"),
        ("1.20", "", 75, "importes incompatibles"),
        ("", "1.20", 75, "importes incompatibles"),
        ("inf", "", 75, "tipo de cambio inválido"),
        ("-1.20", "", 75, "tipo de cambio inválido"),
    ],
)
def test_import_rejects_incompatible_exchange_data(tmp_path, repository, origin_rate, destination_rate, received, error):
    _write_transfer_csvs(tmp_path, uuid4(), origin_rate, destination_rate, received)

    with pytest.raises(SystemExit, match=error):
        run_import(repository.db_path, tmp_path, force=False, dry_run=False)

    assert repository.load("source") == repository.load("destination") == []


def test_partial_force_preserves_counterpart_and_rejects_orphan(tmp_path, repository):
    link = uuid4()
    _write_transfer_csvs(tmp_path, link, "1.25", "1.25")
    run_import(repository.db_path, tmp_path, force=False, dry_run=False)
    surviving_leg, = repository.load("destination")
    versions = repository.load_movement_versions("destination")

    partial = tmp_path / "partial"
    partial.mkdir()
    source_csv = partial / "source.csv"
    source_csv.write_text(
        "Fecha,Tipo,Concepto,Subconcepto,Total,Saldo,TransferLinkId\n"
        f"2026-07-03,Transferencia,A DESTINATION,Reference,100,-100,{link}\n"
    )
    run_import(repository.db_path, partial, force=True, dry_run=False)
    updated_leg, = repository.load("source")
    assert (updated_leg.transfer_link_id, updated_leg.subconcept) == (link, "Reference")
    assert repository.load("destination") == [surviving_leg]
    assert repository.load_movement_versions("destination") == versions

    source_csv.write_text(
        "Fecha,Tipo,Concepto,Total,Saldo,TransferLinkId\n"
        f"2026-07-03,Transferencia,A DESTINATION,90,-90,{link}\n"
    )
    with pytest.raises(SystemExit, match="importes incompatibles"):
        run_import(repository.db_path, partial, force=True, dry_run=False)

    source_csv.write_text("Fecha,Tipo,Concepto,Total,Saldo\n2026-07-03,Gasto,Expense,100,-100\n")
    with pytest.raises(SystemExit, match="dos patas compatibles"):
        run_import(repository.db_path, partial, force=True, dry_run=False)

    assert repository.load("source") == [updated_leg]
    assert repository.load("destination") == [surviving_leg]
    assert repository.load_movement_versions("destination") == versions


def test_legacy_backfill_pairs_only_the_final_rows_when_replacing_both_accounts(tmp_path, repository):
    header = "Fecha,Tipo,Concepto,Total,Saldo\n"
    previous = tmp_path / "previous"
    previous.mkdir()
    (previous / "destination.csv").write_text(header + "2026-07-04 09:00:00,Ingreso,Desde SOURCE,10,10\n")
    run_import(repository.db_path, previous, force=False, dry_run=False)
    assert repository.load("destination")[0].transfer_link_id is None

    source_csv = tmp_path / "source.csv"
    destination_csv = tmp_path / "destination.csv"
    source_csv.write_text(header + "2026-07-04 10:00:00,Transferencia,A Destination,20,-20\n")
    destination_csv.write_text(header + "2026-07-04 10:00:00,Ingreso,Desde SOURCE,25,25\n")
    csv_repo = CSVMovementRepository({"source": str(source_csv), "destination": str(destination_csv)})
    migrate_accounts(csv_repo, repository, force=True, dry_run=False)

    source, = repository.load("source")
    destination, = repository.load("destination")
    assert (source.amount, destination.amount) == (20, 25)
    assert source.transfer_link_id is not None
    assert source.transfer_link_id == destination.transfer_link_id


def test_force_backfills_two_legacy_replacements_and_rolls_back_a_failed_batch(tmp_path, repository):
    _write_transfer_csvs(tmp_path, uuid4(), "1.25", "1.25")
    run_import(repository.db_path, tmp_path, force=False, dry_run=False)

    header = "Fecha,Tipo,Concepto,Total,Saldo\n"
    source_csv = tmp_path / "source.csv"
    destination_csv = tmp_path / "destination.csv"
    source_csv.write_text(header + "2026-07-04 10:00:00,Transferencia,A Destination,20,-20\n")
    destination_csv.write_text(header + "2026-07-04 10:00:00,Ingreso,Desde SOURCE,25,25\n")
    run_import(repository.db_path, tmp_path, force=True, dry_run=False)

    source, = repository.load("source")
    destination, = repository.load("destination")
    assert (source.amount, destination.amount) == (20, 25)
    assert source.transfer_link_id is not None
    assert source.transfer_link_id == destination.transfer_link_id

    versions = {key: repository.load_movement_versions(key) for key in ("source", "destination")}
    source_csv.write_text(header + "2026-07-04 10:00:00,Transferencia,A Destination,40,-40\n")
    destination_csv.write_text(header + "2026-07-04 10:00:00.123456789,Ingreso,Desde SOURCE,50,50\n")
    with pytest.raises(SystemExit, match="Invariantes no coinciden"):
        run_import(repository.db_path, tmp_path, force=True, dry_run=False)

    assert repository.load("source") == [source]
    assert repository.load("destination") == [destination]
    assert {key: repository.load_movement_versions(key) for key in versions} == versions
