from datetime import datetime
from zoneinfo import ZoneInfo

from domain.entities import Movement
from domain.services.mensual import compute_mensual

TZ = ZoneInfo("Europe/Madrid")
REFERENCE = datetime(2026, 10, 15, tzinfo=TZ)


def movement(date, amount, kind="Gasto", concept="Super", subconcept=None, link=None):
    return Movement(
        account_id="cash", occurred_at=datetime.fromisoformat(date).replace(tzinfo=TZ),
        type=kind, concept=concept, subconcept=subconcept, amount=amount, transfer_link_id=link,
    )


def test_series_keep_gross_refunds_and_net_and_income_excludes_refunds():
    result = compute_mensual([
        movement("2026-09-01", 500, kind="Nómina", concept="Empresa"),
        movement("2026-09-02", 100, subconcept="Super"),
        movement("2026-09-03", 40, kind="Devolución", subconcept="Super"),
        movement("2026-10-01", 30, kind="Devolución", concept="Tienda"),
        movement("2026-10-02", 200, kind="Ingreso", concept="Extra"),
    ], "all", None, REFERENCE)

    assert result["meses"] == ["2026-09", "2026-10"]
    assert result["mediaBalance"] == 335.0
    assert result["ingresos"] == [500, 200]
    assert result["gastosBrutos"] == [100, 0]
    assert result["devoluciones"] == [40, 30]
    assert result["gastos"] == [60, -30]
    assert result["balance"] == [440, 230]
    assert result["gastos"] == [gross - refunds for gross, refunds in zip(result["gastosBrutos"], result["devoluciones"])]


def test_media_balance_counts_empty_months_as_zero_by_range():
    items = [
        movement("2026-09-02", 100, subconcept="Super"),
        movement("2026-09-03", 40, kind="Devolución", subconcept="Super"),
        movement("2026-10-01", 30, kind="Devolución", concept="Tienda"),
        movement("2026-10-02", 200, kind="Ingreso", concept="Extra"),
    ]
    assert compute_mensual(items, "1m", None, REFERENCE)["mediaBalance"] is None
    assert compute_mensual(items, "3m", None, REFERENCE)["mediaBalance"] == 56.67
    assert compute_mensual(items, "6m", None, REFERENCE)["mediaBalance"] == 28.33
    assert compute_mensual(items, "year", "2026", REFERENCE)["mediaBalance"] == 17.0
    assert compute_mensual(items, "year", "2025", REFERENCE)["mediaBalance"] is None
    assert compute_mensual(items, "custom", "2026-08:2026-10", REFERENCE)["mediaBalance"] == 56.67
    assert compute_mensual(items, "custom", "2026-09:2026-10", REFERENCE)["mediaBalance"] == 85.0
    assert compute_mensual(items, "custom", "2026-10:2026-10", REFERENCE)["mediaBalance"] is None
    assert compute_mensual([movement("2026-10-01", 100)], "3m", None, REFERENCE)["mediaBalance"] == -33.33


def test_media_balance_negative_and_year_crossing():
    items = [movement("2026-10-01", 100)]
    assert compute_mensual(items, "1m", None, REFERENCE)["mediaBalance"] is None
    assert compute_mensual(items, "3m", None, REFERENCE)["mediaBalance"] == -33.33
    january = datetime(2026, 1, 10, tzinfo=TZ)
    result = compute_mensual([movement("2025-12-05", 50, kind="Ingreso")], "3m", None, january)
    assert result["meses"] == ["2025-12"]
    assert result["mediaBalance"] == 16.67


def test_media_balance_zero_is_not_null_in_multi_month_period():
    items = [
        movement("2026-09-01", 100),
        movement("2026-09-02", 100, kind="Devolución"),
    ]
    result = compute_mensual(items, "3m", None, REFERENCE)
    assert result["mediaBalance"] == 0.0
    assert result["mediaBalance"] is not None


def test_media_balance_is_none_without_data():
    assert compute_mensual([], "3m", None, REFERENCE)["mediaBalance"] is None
    assert compute_mensual([], "all", None, REFERENCE)["mediaBalance"] is None
    assert compute_mensual([movement("2026-10-01", 100)], "year", "2025", REFERENCE)["mediaBalance"] is None


def test_external_outflow_counts_gross_once_and_linked_transfer_counts_neither():
    import uuid

    linked = movement("2026-10-01", 999, kind="Transferencia", concept="Entre cuentas", link=uuid.uuid4())
    result = compute_mensual([
        movement("2026-10-01", 50, kind="Transferencia", concept="Externa"),
        linked,
    ], "1m", None, REFERENCE)

    assert result["gastosBrutos"] == [50]
    assert result["devoluciones"] == [0]
    assert result["gastos"] == [50]
    assert result["balance"] == [-50]
