from datetime import datetime
from zoneinfo import ZoneInfo

from domain.services.currencies import in_currency, resolve_currency
from domain.services.period_filter import filter_by_field
from domain.services.positions import compute_closed_positions, compute_open_positions

from .atomic import atomic_read


TZ = ZoneInfo("Europe/Madrid")


class GetBettingReportUseCase:
    def __init__(self, repository):
        self.repository = repository

    @atomic_read
    def execute(self, account_id: str, range_type: str, year: int | str | None, reference: datetime, currency: str | None = None) -> dict:
        account = self.repository.get_account(account_id)
        currency = resolve_currency(account.currency, currency)
        reference_local = reference.astimezone(TZ)
        movements = in_currency(self.repository.load(account_id), currency)

        all_bets = [m for m in movements if m.type == "Apuestas"]
        open_positions = sorted(
            compute_open_positions(movements, "Apuestas", "Apuestas_r", include_subconcept=True),
            key=lambda p: p.fi, reverse=True,
        )
        closed_all = compute_closed_positions(movements, "Apuestas", "Apuestas_r", include_subconcept=True)
        closed_filtered = filter_by_field(closed_all, lambda c: c.fr, range_type, year, reference_local)

        total_apostado = round(sum(m.amount for m in all_bets), 2)
        total_pnl = closed_all[-1].bal_h if closed_all else 0.0
        total_pnl_pct = closed_all[-1].pct_h if closed_all else 0.0
        wins = sum(1 for c in closed_all if c.bal > 0)
        win_rate = round(wins / len(closed_all) * 100, 2) if closed_all else 0.0
        open_total = round(sum(p.monto for p in open_positions), 2)

        return {
            "totalBets": len(all_bets),
            "totalApostado": total_apostado,
            "totalPnL": total_pnl,
            "totalPnLPct": total_pnl_pct,
            "wins": wins,
            "closedCount": len(closed_all),
            "winRate": win_rate,
            "openCount": len(open_positions),
            "openTotal": open_total,
            "openPositions": [
                {
                    "concepto": p.concepto,
                    **({"subconcepto": p.subconcepto} if p.subconcepto is not None else {}),
                    "fi": p.fi,
                    "banca": p.monto,
                }
                for p in open_positions
            ],
            "closedPositions": [
                {
                    "Concepto": c.concepto,
                    **({"Subconcepto": c.subconcepto} if c.subconcepto is not None else {}),
                    "fi": c.fi, "fr": c.fr,
                    "banca": c.invertido, "devuelto": c.devuelto, "bal": c.bal,
                    "crec": c.pct, "balH": c.bal_h, "crecH": c.pct_h,
                }
                for c in closed_filtered
            ],
        }
