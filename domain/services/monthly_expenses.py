from dataclasses import replace
from decimal import ROUND_HALF_EVEN, Decimal

from domain.entities import Movement
from domain.services.consolidated_kpi import account_flows, reconcile
from domain.services.kpi import net_flows
from domain.services.ledger import LedgerService
from domain.services.period_filter import month_end_exclusive, month_start, shift_ym
from domain.value_objects import AccountKind, TIPOS_POSITIVOS

TYPE_ORDER = (
    "Apertura", "Nómina", "Ingreso", "Devolución", "Gasto",
    "Apuesta", "Liquidación de apuesta", "Transferencia entrante", "Transferencia saliente",
)

_DISPLAY_TYPES = {
    "Gasto": "Gasto",
    "Nómina": "Nómina",
    "Ingreso": "Ingreso",
    "Devolución": "Devolución",
    "Apuestas": "Apuesta",
    "Apuestas_r": "Liquidación de apuesta",
    "Transferencia": "Gasto",
    "Saldo Inicial": "Apertura",
}


def _dec(value) -> Decimal:
    return Decimal(str(value))


def _q2(value: Decimal) -> Decimal:
    return value.quantize(Decimal("0.01"), rounding=ROUND_HALF_EVEN)


def _month_of(movement: Movement) -> str:
    return movement.occurred_at.strftime("%Y-%m")


def _in_month(month: str):
    return lambda movement: _month_of(movement) == month


def _display_type(movement: Movement) -> str:
    if movement.transfer_link_id is not None:
        if movement.type == "Ingreso":
            return "Transferencia entrante"
        if movement.type == "Transferencia":
            return "Transferencia saliente"
    return _DISPLAY_TYPES.get(movement.type, movement.type)


def _signed_amount(movement: Movement) -> Decimal:
    amount = _dec(movement.amount)
    return amount if movement.type in TIPOS_POSITIVOS else -amount


def _summary(movements: list[Movement], month: str) -> dict:
    flows = net_flows(movements, _in_month(month), AccountKind.CASH)
    return {
        "ingresos": _dec(flows["ingresos"]),
        "gastosBrutos": _dec(flows["gastosBrutos"]),
        "devoluciones": _dec(flows["devoluciones"]),
        "gastosNetos": _dec(flows["gastos"]),
        "balance": _dec(flows["balance"]),
    }


def _reconciliation(movements: list[Movement], month: str, summary: dict) -> dict:
    start, end = month_start(month), month_end_exclusive(month)
    flows = account_flows(AccountKind.CASH, movements, lambda stamp: start <= stamp < end)
    conc = reconcile(AccountKind.CASH, movements, flows, (start, end))
    return {
        "saldoInicial": _dec(conc.saldo_inicial),
        "resultado": summary["balance"],
        "transferenciasEntrantes": _dec(conc.transferencias_entrantes),
        "transferenciasSalientes": -_dec(conc.transferencias_salientes),
        "transferencias": _dec(conc.transferencias_entrantes) - _dec(conc.transferencias_salientes),
        "otros": _dec(conc.otros),
        "saldoFinal": _dec(conc.saldo_final),
    }


def _by_type(movements: list[Movement], month: str, previous: str) -> list[dict]:
    grouped: dict[str, dict] = {}
    for movement in movements:
        movement_month = _month_of(movement)
        if movement_month not in (month, previous):
            continue
        index = 0 if movement_month == month else 1
        label = _display_type(movement)
        entry = grouped.setdefault(label, {"label": label, "current": Decimal("0"), "previous": Decimal("0"), "details": {}})
        detail = entry["details"].setdefault((movement.concept, movement.subconcept), [Decimal("0"), Decimal("0")])
        detail[index] += _signed_amount(movement)
        entry["current" if index == 0 else "previous"] += _signed_amount(movement)
    ordered = sorted(grouped.values(), key=lambda entry: (
        TYPE_ORDER.index(entry["label"]) if entry["label"] in TYPE_ORDER else len(TYPE_ORDER),
        entry["label"].casefold(),
    ))
    for entry in ordered:
        by_concept: dict[str, list[dict]] = {}
        concept_raw: dict[str, list[Decimal]] = {}
        for (concept, subconcept), values in sorted(
            entry["details"].items(),
            key=lambda item: (item[0][0].casefold(), item[0][1] is None, (item[0][1] or "").casefold()),
        ):
            detail = {"concepto": concept, "subconcepto": subconcept,
                      "current": _q2(values[0]), "previous": _q2(values[1]),
                      "difference": _q2(values[0] - values[1])}
            by_concept.setdefault(concept, []).append(detail)
            raw = concept_raw.setdefault(concept, [Decimal("0"), Decimal("0")])
            raw[0] += values[0]
            raw[1] += values[1]
        conceptos = [
            {"concepto": concept, "current": _q2(raw[0]), "previous": _q2(raw[1]),
             "difference": _q2(raw[0] - raw[1]), "details": details}
            for concept, details in by_concept.items()
            for raw in (concept_raw[concept],)
        ]
        entry["currentRaw"] = entry["current"]
        entry["previousRaw"] = entry["previous"]
        entry["current"] = _q2(entry["current"])
        entry["previous"] = _q2(entry["previous"])
        entry["difference"] = _q2(entry["current"] - entry["previous"])
        entry["conceptos"] = conceptos
        del entry["details"]
    return ordered


def _entries(movements: list[Movement], month: str) -> list[dict]:
    return [
        {
            "fecha": movement.occurred_at.strftime("%Y-%m-%d %H:%M:%S.%f"),
            "tipo": _display_type(movement),
            "concepto": movement.concept,
            "subconcepto": movement.subconcept,
            "importe": _signed_amount(movement),
            "saldo": _dec(movement.balance),
            "transfer_link_id": str(movement.transfer_link_id) if movement.transfer_link_id else None,
            "exchange_rate": _dec(movement.exchange_rate) if movement.exchange_rate is not None else None,
        }
        for movement in movements if _month_of(movement) == month
    ]


def monthly_extract_entries(movements: list[Movement], month: str) -> list[dict]:
    return [
        {
            "id": str(movement.id),
            "cuenta": movement.account_id,
            "fecha": movement.occurred_at.strftime("%Y-%m-%d %H:%M:%S.%f"),
            "tipo": _display_type(movement),
            "tipoOriginal": movement.type,
            "concepto": movement.concept,
            "subconcepto": movement.subconcept,
            "moneda": movement.currency,
            "importe": _signed_amount(movement),
            "saldo": _dec(movement.balance),
            "transfer_link_id": str(movement.transfer_link_id) if movement.transfer_link_id else None,
            "exchange_rate": _dec(movement.exchange_rate) if movement.exchange_rate is not None else None,
        }
        for movement in movements if _month_of(movement) == month
    ]


def _check(movements: list[Movement], month: str, reconciliation: dict, entries: list[dict], expected: list[float]) -> dict:
    variacion = reconciliation["saldoFinal"] - reconciliation["saldoInicial"]
    extracto = sum((entry["importe"] for entry in entries), Decimal("0"))
    discrepancies = [
        {"fecha": movement.occurred_at.strftime("%Y-%m-%d %H:%M:%S.%f"),
         "tipo": _display_type(movement), "concepto": movement.concept,
         "esperado": _dec(rounded), "registrado": _dec(movement.balance)}
        for movement, rounded in zip(movements, expected)
        if _month_of(movement) <= month and _dec(movement.balance) != _dec(rounded)
    ]
    return {
        "variacion": _q2(variacion),
        "extracto": extracto,
        "diferencia": extracto - variacion,
        "estado": "discrepancia" if discrepancies else "exacto",
        "discrepancias": discrepancies,
    }


def monthly_expense_section(currency: str, movements: list[Movement], month: str) -> dict:
    previous = shift_ym(month, -1)
    current = _summary(movements, month)
    previous_summary = _summary(movements, previous)
    reconciliation = _reconciliation(movements, month, current)
    previous_reconciliation = _reconciliation(movements, previous, previous_summary)
    entries = _entries(movements, month)
    previous_entries = _entries(movements, previous)
    expected = [copy.balance for copy in LedgerService().recalculate_balances([replace(m) for m in movements])]
    return {
        "currency": currency,
        "month": month,
        "previous": previous,
        "summary": current,
        "previousSummary": previous_summary,
        "byType": _by_type(movements, month, previous),
        "entries": entries,
        "reconciliation": reconciliation,
        "previousReconciliation": previous_reconciliation,
        "check": _check(movements, month, reconciliation, entries, expected),
        "previousCheck": _check(movements, previous, previous_reconciliation, previous_entries, expected),
    }
