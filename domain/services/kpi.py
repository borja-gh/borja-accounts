"""
Traducción de computeKPIs / calendarMonthStart / monthKey / periodSlices
(index.html) al backend -- Bloque 4 del refactor.

Corrige un bug real de zona horaria que existía en el original (ver
tests/README.md para el detalle):
`pm` (período anterior, rama kpi_type="mes") reproducía
`new Date(y, m, 1).toISOString().slice(0,7)`, que bajo un TZ de offset
positivo (Europe/Madrid) construye medianoche LOCAL y, al convertirla a
UTC para leer el mes, cruza hacia el mes anterior al que corresponde. El
fix: no pasar por UTC en absoluto para decidir "a qué mes de calendario
pertenece esta fecha" -- usar siempre los componentes locales del
instante, igual que ya hacía correctamente calendar_month_start().

`reference` (instante UTC) sustituye a `new Date()`/`datetime.now()`: nunca
se lee el reloj real aquí, se recibe explícito desde el caso de uso -- así
el resultado es reproducible en el golden master sin importar cuándo se
ejecute.
"""
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from domain.entities import Movement
from domain.services.calendar import month_key
from domain.services.period_filter import (
    natural_quarter_window,
    month_end_exclusive,
    month_start,
    months_between,
    parse_custom_range,
    shift_ym,
)
from domain.services.transfers import is_transfer_in
from domain.services.expenses import gross_expense_amount, refund_amount
from domain.value_objects import AccountKind

TZ = ZoneInfo("Europe/Madrid")

# Ingresos/Gastos/Balance del período son netos, no una suma bruta por tipo:
# - Devolución contrarresta Gasto (un gasto parcialmente devuelto reduce el
#   gasto neto, no aparece como un ingreso nuevo) -- por eso no está en
#   TIPOS_KPI_ING, y se resta explícitamente de "gastos" en net_flows.
# - Una Transferencia enlazada no cuenta como gasto ni ingreso -- mover
#   dinero entre cuentas propias no es un gasto real. Una Transferencia
#   sin enlace en CASH sí entra en gastosBrutos: es una salida sin
#   contraparte registrada, y la conciliación no la resta de nuevo.
# - Un "Ingreso" que en realidad es una transferencia entrante (lleva
#   transfer_link_id; ver is_transfer_in) tampoco cuenta como ingreso
#   real, por el mismo motivo. Un Ingreso «Desde el trabajo» sin enlace
#   sí cuenta.
# - Balance = ingresos - gastos (ambos ya netos) -- ya no es el cambio bruto
#   de saldo de la cuenta: Transferencia/Apuestas/Inversión no pesan en él,
#   igual que no pesan en ingresos/gastos, para que los tres KPIs cuadren
#   siempre entre sí.
TIPOS_KPI_ING = {"Nómina", "Ingreso"}


def _r2(v: float) -> float:
    return round(v, 2)


def _fecha_str(m: Movement) -> str:
    return m.occurred_at.strftime("%Y-%m-%d %H:%M:%S")


def net_flows(movements: list[Movement], in_period, kind: AccountKind = AccountKind.CASH) -> dict:
    ing = gross = refunds = 0.0
    for m in movements:
        if not in_period(m):
            continue
        if m.type in TIPOS_KPI_ING and not is_transfer_in(m):
            ing += m.amount
        gross += gross_expense_amount(m, kind)
        refunds += refund_amount(m)
    return {
        "ingresos": _r2(ing), "gastosBrutos": _r2(gross), "devoluciones": _r2(refunds),
        "gastos": _r2(gross - refunds), "balance": _r2(ing - (gross - refunds)),
        "entradas": _r2(ing + refunds),
    }


@dataclass
class PeriodDelta:
    diff: float


@dataclass
class KPIResult:
    saldo: float
    ingresos: float
    ingresos_delta: PeriodDelta
    gastos: float
    gastos_delta: PeriodDelta
    gastos_brutos: float
    gastos_brutos_delta: PeriodDelta
    devoluciones: float
    devoluciones_delta: PeriodDelta
    balance: float
    balance_delta: PeriodDelta
    entradas: float
    entradas_delta: PeriodDelta


def _delta(curr: float, prv: float) -> PeriodDelta:
    return PeriodDelta(diff=_r2(curr - prv))


def compute_kpis(movements: list[Movement], kpi_type: str, reference: datetime, custom_range: str | None = None, kind: AccountKind = AccountKind.CASH) -> KPIResult:
    """reference: instante UTC (tz-aware). kpi_type: 'mes' (default) |
    'trimestre' | 'año' | 'custom' (requiere custom_range='YYYY-MM:YYYY-MM').
    Para 'custom', el "período anterior" del delta es el mismo número de
    meses inmediatamente antes de `from_ym` -- no hay otra definición
    derivable de un rango arbitrario."""
    saldo = movements[-1].balance if movements else 0.0
    reference_local = reference.astimezone(TZ)

    def flows(predicate):
        return net_flows(movements, predicate, kind)

    if kpi_type == "trimestre":
        cut, cut_end, prev_cut = natural_quarter_window(reference_local)
        curr = flows(lambda m: cut <= _fecha_str(m) < cut_end)
        prv = flows(lambda m: prev_cut <= _fecha_str(m) < cut)
    elif kpi_type == "año":
        y = str(reference_local.year)
        py = str(reference_local.year - 1)
        curr = flows(lambda m: _fecha_str(m).startswith(y))
        prv = flows(lambda m: _fecha_str(m).startswith(py))
    elif kpi_type == "custom":
        from_ym, to_ym = parse_custom_range(custom_range)
        cut = month_start(from_ym)
        cut_end = month_end_exclusive(to_ym)
        n = months_between(from_ym, to_ym)
        prev_cut = month_start(shift_ym(from_ym, -n))
        curr = flows(lambda m: cut <= _fecha_str(m) < cut_end)
        prv = flows(lambda m: prev_cut <= _fecha_str(m) < cut)
    else:
        m_key = month_key(reference_local, 0)
        pm_key = month_key(reference_local, -1)
        curr = flows(lambda m: _fecha_str(m)[:7] == m_key)
        prv = flows(lambda m: _fecha_str(m)[:7] == pm_key)

    return KPIResult(
        saldo=saldo,
        ingresos=curr["ingresos"], ingresos_delta=_delta(curr["ingresos"], prv["ingresos"]),
        gastos=curr["gastos"], gastos_delta=_delta(curr["gastos"], prv["gastos"]),
        gastos_brutos=curr["gastosBrutos"], gastos_brutos_delta=_delta(curr["gastosBrutos"], prv["gastosBrutos"]),
        devoluciones=curr["devoluciones"], devoluciones_delta=_delta(curr["devoluciones"], prv["devoluciones"]),
        balance=curr["balance"], balance_delta=_delta(curr["balance"], prv["balance"]),
        entradas=curr["entradas"], entradas_delta=_delta(curr["entradas"], prv["entradas"]),
    )
