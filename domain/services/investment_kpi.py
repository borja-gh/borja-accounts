"""Traducción de computeIbkrKPIs/openCarterasSnapshot (index.html, cuenta INVESTMENT)."""
from dataclasses import dataclass
from datetime import datetime
from zoneinfo import ZoneInfo

from domain.entities import Movement, PortfolioHolding
from domain.services.period_slices import period_slices
from domain.services.portfolio_holdings import compute_open_investment_summary
from domain.services.positions import compute_closed_positions
from domain.services.transfers import is_transfer_in, is_transfer_out

TZ = ZoneInfo("Europe/Madrid")


def _r2(v: float) -> float:
    return round(v, 2)


def _fecha_str(m: Movement) -> str:
    return m.occurred_at.strftime("%Y-%m-%d %H:%M:%S")


@dataclass
class Delta:
    diff: float


@dataclass
class InvestmentKPIResult:
    saldo: float
    saldo_preventa: float
    caja: float
    aportado: float
    aportado_delta: Delta
    en_carteras: float
    en_carteras_count: int
    pnl: float
    pnl_delta: Delta


def _delta(curr: float, prv: float) -> Delta:
    return Delta(diff=_r2(curr - prv))


def compute_investment_kpis(movements: list[Movement], holdings: list[PortfolioHolding],
                            saldo: float, kpi_type: str, reference: datetime,
                            internal_links=frozenset()) -> InvestmentKPIResult:
    reference_local = reference.astimezone(TZ)
    slices = period_slices(kpi_type, reference_local)

    summary = compute_open_investment_summary(movements, holdings)
    en_carteras_count = summary.count
    en_carteras = summary.capital_usd
    saldo = _r2(saldo)
    caja = _r2(saldo - en_carteras)
    saldo_preventa = _r2(saldo + summary.presale_delta_usd)

    def aportado(rs):
        rec = sum(m.amount for m in rs if is_transfer_in(m))
        sent = sum(m.amount for m in rs if is_transfer_out(m))
        return _r2(rec - sent)

    external = [m for m in movements if m.transfer_link_id not in internal_links]
    curr_a = aportado([m for m in external if slices.in_curr(_fecha_str(m))])
    prv_a = aportado([m for m in external if slices.in_prv(_fecha_str(m))])

    closed = compute_closed_positions(movements, "Inversión", "Inversión_r")

    def pnl(items):
        return _r2(sum(c.bal for c in items))

    curr_p = pnl([c for c in closed if slices.in_curr(c.fr)])
    prv_p = pnl([c for c in closed if slices.in_prv(c.fr)])

    return InvestmentKPIResult(
        saldo=saldo, saldo_preventa=saldo_preventa, caja=caja,
        aportado=curr_a, aportado_delta=_delta(curr_a, prv_a),
        en_carteras=en_carteras, en_carteras_count=en_carteras_count,
        pnl=curr_p, pnl_delta=_delta(curr_p, prv_p),
    )
