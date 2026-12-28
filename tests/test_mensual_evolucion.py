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
    assert result["ingresos"] == [500, 200]
    assert result["gastosBrutos"] == [100, 0]
    assert result["devoluciones"] == [40, 30]
    assert result["gastos"] == [60, -30]
    assert result["balance"] == [440, 230]
    assert result["gastos"] == [gross - refunds for gross, refunds in zip(result["gastosBrutos"], result["devoluciones"])]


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
