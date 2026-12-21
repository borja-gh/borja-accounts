from datetime import datetime

from domain.services.currencies import MIXED, in_currency, resolve_currency
from domain.services.investment_kpi import InvestmentKPIResult, compute_investment_kpis
from domain.services.ledger import LedgerService
from domain.services.portfolio_holdings import build_investment_ledger
from domain.services.transfers import is_transfer_in, is_transfer_out

from .atomic import atomic_read


class GetInvestmentKPIsUseCase:
    def __init__(self, repository, ledger: LedgerService):
        self.repository = repository
        self.ledger = ledger

    @atomic_read
    def execute(self, account_id: str, kpi_type: str, reference: datetime, currency: str | None = None) -> InvestmentKPIResult:
        account = self.repository.get_account(account_id)
        currency = resolve_currency(account.currency, currency)
        history = self.repository.load(account_id)
        movements = in_currency(history, currency)
        holdings = in_currency(self.repository.list_portfolio_holdings(account_id), currency)
        combined = build_investment_ledger(account_id, movements, holdings, self.ledger) if holdings else movements
        saldo = combined[-1].balance if combined else 0.0
        internal_links = set()
        if account.currency == MIXED:
            outgoing = {m.transfer_link_id for m in history if is_transfer_out(m)}
            incoming = {m.transfer_link_id for m in history if is_transfer_in(m)}
            internal_links = outgoing & incoming
        return compute_investment_kpis(movements, holdings, saldo, kpi_type, reference, internal_links)
