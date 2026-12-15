from datetime import datetime
from zoneinfo import ZoneInfo

from domain.entities import Movement
from domain.services.gastos import compute_gastos_ranking


TZ = ZoneInfo("Europe/Madrid")
REFERENCE = datetime(2026, 10, 15, 12, tzinfo=TZ)


def movement(concept: str, date: str, amount: float,
             subconcept: str | None = None) -> Movement:
    return Movement(
        account_id="cash",
        occurred_at=datetime.fromisoformat(date).replace(tzinfo=TZ),
        type="Gasto",
        concept=concept,
        amount=amount,
        subconcept=subconcept,
    )


def test_average_divides_by_months_since_first_occurrence_even_without_later_spend():
    result = compute_gastos_ranking(
        [movement("A", "2026-04-12", 70)], "all", None, REFERENCE, "media"
    )

    entry = result["entries"][0]
    assert (entry["concepto"], entry["valor"]) == ("A", 10.0)
    assert (entry["mesesConGasto"], entry["mesesEvaluados"]) == (1, 7)
    assert entry["desviacion"] == 24.49
    assert result["meses"] == [
        "2026-04", "2026-05", "2026-06", "2026-07", "2026-08", "2026-09", "2026-10",
    ]
    assert entry["mensual"] == [70.0, 0.0, 0.0, 0.0, 0.0, 0.0, 0.0]


def test_average_uses_selected_range_for_existing_and_new_concepts():
    movements = [
        movement("Anterior", "2026-01-10", 100),
        movement("Anterior", "2026-10-10", 90),
        movement("Nuevo", "2026-09-10", 60),
        movement("Nuevo", "2026-10-11", 60),
    ]

    result = compute_gastos_ranking(movements, "3m", None, REFERENCE, "media")

    assert [(entry["concepto"], entry["valor"]) for entry in result["entries"]] == [
        ("Nuevo", 40.0),
        ("Anterior", 30.0),
    ]
    assert [entry["mesesEvaluados"] for entry in result["entries"]] == [3, 3]


def test_media_divides_by_every_month_of_the_range_for_any_concept():
    movements = [
        Movement(
            account_id="cash", occurred_at=datetime(2026, 1, 1, tzinfo=TZ),
            type="Saldo Inicial", concept="Apertura", amount=1000,
        ),
        movement("Tardío", "2026-04-12", 70),
        movement("Puntual", "2026-10-12", 70),
    ]

    result = compute_gastos_ranking(movements, "all", None, REFERENCE, "media")
    entries = {entry["concepto"]: entry for entry in result["entries"]}

    assert entries["Tardío"]["valor"] == 7.0
    assert (entries["Tardío"]["mesesConGasto"], entries["Tardío"]["mesesEvaluados"]) == (1, 10)
    assert entries["Puntual"]["valor"] == 7.0
    assert (entries["Puntual"]["mesesConGasto"], entries["Puntual"]["mesesEvaluados"]) == (1, 10)
    assert all("recurrente" not in entry for entry in result["entries"])


def test_total_mode_is_unchanged():
    result = compute_gastos_ranking(
        [movement("A", "2026-04-12", 70)], "all", None, REFERENCE, "total"
    )

    assert [(entry["concepto"], entry["valor"]) for entry in result["entries"]] == [
        ("A", 70.0),
    ]


def test_breakdown_groups_subconcepts_without_changing_parent_average():
    movements = [
        movement("Concierto", "2026-04-12", 70, subconcept="Artista A"),
        movement("Concierto", "2026-05-12", 20, subconcept="Artista B"),
        movement("Concierto", "2026-05-13", 10),
    ]

    result = compute_gastos_ranking(movements, "all", None, REFERENCE, "media")
    entry = result["entries"][0]

    assert entry["valor"] == 14.29
    assert entry["mesesEvaluados"] == 7
    assert entry["desglose"] == [
        {"subconcepto": "Artista A", "valor": 10.0},
        {"subconcepto": "Artista B", "valor": 2.86},
        {"subconcepto": None, "valor": 1.43},
    ]


def test_puntual_subconceptos_quedan_fuera_del_desglose():
    movements = [
        movement("Salida", "2026-04-10", 40, subconcept="Cena"),
        movement("Salida", "2026-05-10", 20, subconcept="Viaje"),
    ]
    ranking = compute_gastos_ranking(
        movements, "all", None, REFERENCE, "total", puntual={("Salida", "Viaje")},
    )
    entry = ranking["entries"][0]
    assert [g["subconcepto"] for g in entry["desglose"]] == ["Cena"]
    assert ranking["puntualSubconceptos"] == [["Salida", "Viaje"]]


def test_breakdown_is_omitted_when_only_one_subconcept_value_exists():
    result = compute_gastos_ranking(
        [movement("Café", "2026-10-12", 8, subconcept="Desayuno")],
        "all", None, REFERENCE, "total",
    )

    assert result["entries"][0]["desglose"] == []
