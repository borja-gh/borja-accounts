import hashlib
import json
import math
import re
from copy import copy
from dataclasses import asdict, is_dataclass
from datetime import datetime, timezone

from application.agent_errors import AgentAPIError
from domain.exceptions import (
    CashBudgetNotFoundError, DomainError, PortfolioHoldingNotFoundError,
    ProtectedInitialBalanceError,
)
from domain.services.currencies import CURRENCIES, MIXED, in_currency, resolve_currency
from domain.services.expenses import expense_amount, is_external_outflow
from domain.services.holding_amounts import sale_proceeds
from domain.services.ledger import LedgerService
from domain.services.monthly_expenses import monthly_expense_section
from domain.services.portfolio_holdings import build_investment_ledger
from domain.value_objects import AccountKind

from .add_movement import AddMovementUseCase
from .cash_budgets import (
    DeleteCashBudgetUseCase, GetCashBudgetStatusUseCase, GetCashBudgetsUseCase,
    UpsertCashBudgetUseCase,
)
from .close_portfolio import ClosePortfolioUseCase
from .create_portfolio_holding import CreatePortfolioHoldingUseCase
from .delete_movement import DeleteMovementUseCase
from .edit_movement import EditMovementUseCase
from .edit_portfolio_holding import EditPortfolioHoldingUseCase
from .get_account_kpis import GetAccountKPIsUseCase
from .get_consolidated_kpis import GetConsolidatedKPIsUseCase
from .get_investment_kpis import GetInvestmentKPIsUseCase
from .get_portfolio_report import GetPortfolioReportUseCase
from .get_transfers_report import GetTransfersReportUseCase
from .list_closed_portfolio_holdings import ListClosedPortfolioHoldingsUseCase
from .rename_portfolio import RenamePortfolioUseCase
from .transfer_between_accounts import TransferBetweenAccountsUseCase
from .update_portfolio_holding import UpdatePortfolioHoldingUseCase

ORDINARY_TYPES = {"Gasto", "Devolución", "Ingreso", "Nómina"}
MONTH_RE = re.compile(r"[0-9]{4}-(0[1-9]|1[0-2])")


def _resource_version(payload) -> str:
    return hashlib.sha256(json.dumps(payload, sort_keys=True, default=str).encode()).hexdigest()[:16]


def _holding_version(holding) -> str:
    return _resource_version({
        "id": holding.id, "portfolio": holding.portfolio, "ticker": holding.ticker,
        "company": holding.company, "shares": holding.shares, "price": holding.price_usd,
        "capital": holding.capital_usd, "buy_commission": holding.buy_commission,
        "sale_commission": holding.sale_commission, "close_price": holding.close_price_usd,
        "current_price": holding.current_price_usd, "note": holding.note,
        "contributed_at": holding.contributed_at, "currency": holding.currency,
    })


def _budget_version(budget) -> str:
    return _resource_version({
        "id": budget.id, "period_type": budget.period_type, "year": budget.year,
        "month": budget.month, "amount": budget.amount, "currency": budget.currency,
    })


class _ExplicitFx:
    """FX declarado por el cliente (divisa origen -> tasa a la divisa destino).
    Sin tasa explícita no hay conversión: el consolidado no consulta
    mercados automáticamente."""

    def __init__(self, rates):
        self.rates = rates

    def get_fx_rate(self, source, target):
        if source == target:
            return 1.0
        if source not in self.rates:
            raise AgentAPIError(422, "explicit_fx_required",
                                f"Envía la tasa explícita {source}→{target} en fx_rates.")
        return self.rates[source]


class AgentIntegration:
    def __init__(self, repository, tokens):
        self.repository = repository
        self.tokens = tokens
        self.ledger = LedgerService()

    def accounts(self, secret):
        with self.repository.transaction(write=False):
            token_id = self.tokens.authenticate(secret)
            grants = self.tokens.grants(token_id)
            return [{"id": a.id, "name": a.name, "kind": a.kind.value, "currency": a.currency,
                     "permissions": grants[a.id]}
                    for a in self.repository.list_accounts() if a.id in grants]

    def _movement(self, movement, can_update):
        linked = movement.transfer_link_id is not None or movement.type == "Transferencia"
        return {"id": str(movement.id), "occurred_at": movement.occurred_at.isoformat(),
                "type": movement.type, "concept": None if linked else movement.concept,
                "subconcept": None if linked else movement.subconcept, "amount": movement.amount,
                "currency": movement.currency,
                "editable": can_update and not linked and movement.type in ORDINARY_TYPES,
                "version": self.tokens.version(movement.id)}

    def movements(self, secret, account_id, *, offset, limit, date_from, date_to, movement_type, concept, currency=None):
        with self.repository.transaction(write=False):
            token_id = self.tokens.authorize(secret, account_id, "movements:read")
            can_update = "movements:update" in self.tokens.grants(token_id)[account_id]
            rows = self.repository.load(account_id)
            if currency is not None:
                resolve_currency(self.repository.get_account(account_id).currency, currency)
                rows = in_currency(rows, currency)
            movements = [self._movement(m, can_update) for m in rows]
            filtered = [m for m in movements
                        if (date_from is None or m["occurred_at"] >= date_from.isoformat())
                        and (date_to is None or m["occurred_at"] <= date_to.isoformat())
                        and (movement_type is None or m["type"] == movement_type)
                        and (concept is None or m["concept"] == concept)]
            return {"items": filtered[offset:offset + limit], "total": len(filtered), "offset": offset, "limit": limit}

    def movement(self, secret, account_id, movement_id):
        with self.repository.transaction(write=False):
            token_id = self.tokens.authorize(secret, account_id, "movements:read")
            can_update = "movements:update" in self.tokens.grants(token_id)[account_id]
            return self._movement(self._find(account_id, movement_id)[1], can_update)

    def concepts(self, secret, account_id, movement_type, currency=None):
        with self.repository.transaction(write=False):
            self.tokens.authorize(secret, account_id, "movements:read")
            if currency is not None:
                resolve_currency(self.repository.get_account(account_id).currency, currency)
            catalog: dict[str, dict[str, set[str]]] = {}
            for movement in self.repository.load(account_id):
                if movement.transfer_link_id is not None or movement.type == "Transferencia":
                    continue
                if movement_type is not None and movement.type != movement_type:
                    continue
                if currency is not None and movement.currency != currency:
                    continue
                subconcepts = catalog.setdefault(movement.type, {}).setdefault(movement.concept, set())
                if movement.subconcept:
                    subconcepts.add(movement.subconcept)
            return [
                {"type": kind, "concepts": [
                    {"concept": concept, "subconcepts": sorted(subconcepts)}
                    for concept, subconcepts in sorted(concepts.items())
                ]}
                for kind, concepts in sorted(catalog.items())
            ]

    def _find(self, account_id, movement_id):
        for idx, movement in enumerate(self.repository.load(account_id)):
            if movement.id == movement_id:
                return idx, movement
        raise AgentAPIError(404, "movement_not_found", "Movimiento no encontrado en esta cuenta.")

    def balance(self, secret, account_id, currency=None, at=None):
        with self.repository.transaction(write=False):
            self.tokens.authorize(secret, account_id, "balances:read")
            account = self.repository.get_account(account_id)
            currency = resolve_currency(account.currency, currency)
            movements = in_currency(self.repository.load(account_id), currency)
            if account.kind == AccountKind.INVESTMENT:
                movements = build_investment_ledger(account_id, movements,
                                                    in_currency(self.repository.list_portfolio_holdings(account_id), currency),
                                                    self.ledger)
            if at is not None:
                movements = [m for m in movements if m.occurred_at <= at]
            result = {"account_id": account_id, "currency": currency,
                      "balance": movements[-1].balance if movements else 0.0}
            if at is not None:
                result["at"] = at.isoformat()
            return result

    def expenses(self, secret, account_id, date_from, date_to, currency=None):
        with self.repository.transaction(write=False):
            self.tokens.authorize(secret, account_id, "expenses:read")
            account = self.repository.get_account(account_id)
            currency = resolve_currency(account.currency, currency)
            totals = {}
            for m in in_currency(self.repository.load(account_id), currency):
                amount = expense_amount(m, account.kind)
                if amount == 0:
                    continue
                if date_from and m.occurred_at < date_from or date_to and m.occurred_at > date_to:
                    continue
                key = "Transferencias externas" if is_external_outflow(m) and account.kind == AccountKind.CASH else m.concept
                totals[key] = totals.get(key, 0) + amount
            return {"account_id": account_id, "currency": currency,
                    "total": round(sum(totals.values()), 2),
                    "concepts": [{"concept": c, "net_expense": round(v, 2)} for c, v in sorted(totals.items())]}

    # -- helpers compartidos -------------------------------------------------

    @staticmethod
    def _data(data):
        mapping = {"type": "tipo", "concept": "concepto", "subconcept": "subconcepto",
                   "amount": "total", "occurred_at": "fecha", "currency": "currency"}
        return {mapping[k]: v for k, v in data.items()}

    @staticmethod
    def _request_hash(operation, data):
        return hashlib.sha256(
            json.dumps({"operation": operation, "data": data}, sort_keys=True, default=str).encode()
        ).hexdigest()

    def _idempotent(self, token_id, account_id, key, operation, data):
        request_hash = self._request_hash(operation, data)
        return request_hash, self.tokens.replay(token_id, account_id, key, request_hash)

    @staticmethod
    def _require_if_match(if_match, expected):
        if if_match is None:
            raise AgentAPIError(428, "version_required", "Envía If-Match con el ETag obtenido al leer el recurso.")
        if if_match != '"' + expected + '"':
            raise AgentAPIError(412, "stale_version", "El recurso ha cambiado. Lee de nuevo y reaplica el cambio con su nuevo ETag.")

    def _find_holding(self, account_id, holding_id):
        holding = next((h for h in self.repository.list_portfolio_holdings(account_id) if h.id == holding_id), None)
        if holding is None:
            raise AgentAPIError(404, "holding_not_found", "Lote no encontrado en esta cuenta.")
        return holding

    def _find_counterpart(self, account_id, link_id, *, exclude_id=None):
        # Incluye la propia cuenta: una transferencia FX dentro de una
        # cuenta MIXED tiene ambas patas en la misma cuenta.
        for account in self.repository.list_accounts():
            for movement in self.repository.load(account.id):
                if movement.transfer_link_id == link_id and movement.id != exclude_id:
                    return account.id, movement
        return None

    def _validate_amounts(self, account_id):
        if any(not math.isfinite(m.amount) or not math.isfinite(m.balance) for m in self.repository.load(account_id)):
            raise AgentAPIError(422, "amount_overflow", "El importe provoca un desbordamiento del ledger; reduce la cantidad.")

    # -- movimientos ----------------------------------------------------------

    def create(self, secret, account_id, key, data):
        with self.repository.transaction(legacy_transfer_backfill=False):
            token_id = self.tokens.authorize(secret, account_id, "movements:create")
            request_hash, replay = self._idempotent(token_id, account_id, key, "create_movement", data)
            if replay:
                return replay
            previous = {m.id for m in self.repository.load(account_id)}
            AddMovementUseCase(self.repository, self.ledger).execute(account_id, self._data(data))
            self._validate_amounts(account_id)
            movement = next(m for m in self.repository.load(account_id) if m.id not in previous)
            result = {"id": str(movement.id), "version": self.tokens.version(movement.id)}
            self.tokens.audit(token_id, account_id, "movement", movement.id, "create", data.keys(),
                              movement_id=movement.id)
            self.tokens.remember(token_id, account_id, key, request_hash, result)
            return result

    def update(self, secret, account_id, movement_id, if_match, patch):
        with self.repository.transaction(legacy_transfer_backfill=False):
            token_id = self.tokens.authorize(secret, account_id, "movements:update")
            idx, movement = self._find(account_id, movement_id)
            if movement.type not in ORDINARY_TYPES or movement.transfer_link_id is not None:
                raise AgentAPIError(409, "protected_movement", "Este movimiento se gestiona exclusivamente desde la aplicación local.")
            self._require_if_match(if_match, self.tokens.version(movement.id))
            data = {**self._data(patch), "idx": idx}
            EditMovementUseCase(self.repository, self.ledger).execute(account_id, data)
            self._validate_amounts(account_id)
            self.tokens.audit(token_id, account_id, "movement", movement.id, "update", patch.keys(),
                              movement_id=movement.id)
            return {"id": str(movement.id), "version": self.tokens.version(movement.id)}

    def delete_movement(self, secret, account_id, movement_id, if_match):
        with self.repository.transaction(legacy_transfer_backfill=False):
            token_id = self.tokens.authorize(secret, account_id, "movements:delete")
            idx, movement = self._find(account_id, movement_id)
            if movement.transfer_link_id is not None or movement.type == "Transferencia":
                raise AgentAPIError(409, "protected_movement",
                                    "Las transferencias se borran por su ruta de transferencias, con permisos en ambas cuentas.")
            if movement.type not in ORDINARY_TYPES:
                raise AgentAPIError(409, "protected_movement",
                                    "Aperturas y movimientos ligados a lotes no pueden borrarse por la API de agentes.")
            self._require_if_match(if_match, self.tokens.version(movement.id))
            try:
                DeleteMovementUseCase(self.repository, self.ledger).execute(account_id, idx)
            except ProtectedInitialBalanceError as exc:
                raise AgentAPIError(409, "protected_movement", str(exc)) from exc
            self._validate_amounts(account_id)
            self.tokens.audit(token_id, account_id, "movement", movement.id, "delete",
                              ("id",), movement_id=movement.id)

    # -- presupuestos --------------------------------------------------------

    @staticmethod
    def _budget_json(budget, mixed):
        return {
            "id": budget.id, "account_id": budget.account_id, "period_type": budget.period_type,
            "year": budget.year, "month": budget.month, "amount": budget.amount,
            **({"currency": budget.currency} if mixed else {}),
            "version": _budget_version(budget),
        }

    def list_budgets(self, secret, account_id, currency=None):
        with self.repository.transaction(write=False):
            self.tokens.authorize(secret, account_id, "budgets:read")
            account = self.repository.get_account(account_id)
            currency = resolve_currency(account.currency, currency)
            budgets = in_currency(self.repository.list_cash_budgets(account_id), currency)
            return [self._budget_json(b, account.currency == MIXED) for b in budgets]

    def _find_budget(self, account_id, budget_id, currency=None):
        account = self.repository.get_account(account_id)
        if currency is not None:
            resolve_currency(account.currency, currency)
        budget = next((b for b in self.repository.list_cash_budgets(account_id) if b.id == budget_id), None)
        if budget is None or (currency is not None and budget.currency != currency):
            raise AgentAPIError(404, "budget_not_found", "Presupuesto no encontrado en esta cuenta.")
        return budget

    def get_budget(self, secret, account_id, budget_id, currency=None):
        with self.repository.transaction(write=False):
            self.tokens.authorize(secret, account_id, "budgets:read")
            account = self.repository.get_account(account_id)
            return self._budget_json(self._find_budget(account_id, budget_id, currency),
                                     account.currency == MIXED)

    def budget_status(self, secret, account_id, period_type, year, month, reference, currency=None):
        with self.repository.transaction(write=False):
            self.tokens.authorize(secret, account_id, "budgets:read")
            return GetCashBudgetStatusUseCase(self.repository).execute(
                account_id, period_type, year, month, reference or datetime.now(timezone.utc), currency)

    def create_budget(self, secret, account_id, key, data):
        with self.repository.transaction(legacy_transfer_backfill=False):
            token_id = self.tokens.authorize(secret, account_id, "budgets:write")
            request_hash, replay = self._idempotent(token_id, account_id, key, "create_budget", data)
            if replay:
                return replay
            account = self.repository.get_account(account_id)
            currency = resolve_currency(account.currency, data.get("currency"))
            if self.repository.get_cash_budget(account_id, data["period_type"], data["year"],
                                               data.get("month", 0), currency) is not None:
                raise AgentAPIError(409, "budget_exists",
                                    "Ya existe un presupuesto para ese periodo y divisa; edítalo con PATCH e If-Match.")
            UpsertCashBudgetUseCase(self.repository).execute(account_id, {
                "periodType": data["period_type"], "year": data["year"],
                "month": data.get("month", 0), "amount": data["amount"],
                "currency": data.get("currency"),
            })
            account = self.repository.get_account(account_id)
            budget = self.repository.get_cash_budget(account_id, data["period_type"], data["year"],
                                                     data.get("month", 0), data.get("currency"))
            result = self._budget_json(budget, account.currency == MIXED)
            self.tokens.audit(token_id, account_id, "budget", budget.id, "create", data.keys())
            self.tokens.remember(token_id, account_id, key, request_hash, result)
            return result

    def update_budget(self, secret, account_id, budget_id, if_match, data):
        with self.repository.transaction(legacy_transfer_backfill=False):
            token_id = self.tokens.authorize(secret, account_id, "budgets:write")
            budget = self._find_budget(account_id, budget_id)
            self._require_if_match(if_match, _budget_version(budget))
            UpsertCashBudgetUseCase(self.repository).execute(account_id, {
                "periodType": budget.period_type, "year": budget.year, "month": budget.month,
                "amount": data["amount"], "currency": budget.currency,
            })
            account = self.repository.get_account(account_id)
            updated = self.repository.get_cash_budget(account_id, budget.period_type, budget.year,
                                                      budget.month, budget.currency)
            self.tokens.audit(token_id, account_id, "budget", budget.id, "update", data.keys())
            return self._budget_json(updated, account.currency == MIXED)

    def delete_budget(self, secret, account_id, budget_id, if_match):
        with self.repository.transaction(legacy_transfer_backfill=False):
            token_id = self.tokens.authorize(secret, account_id, "budgets:delete")
            budget = self._find_budget(account_id, budget_id)
            self._require_if_match(if_match, _budget_version(budget))
            try:
                DeleteCashBudgetUseCase(self.repository).execute(account_id, budget_id)
            except CashBudgetNotFoundError as exc:
                raise AgentAPIError(404, "budget_not_found", str(exc)) from exc
            self.tokens.audit(token_id, account_id, "budget", budget.id, "delete", ("id",))

    # -- transferencias -------------------------------------------------------

    def list_transfers(self, secret, account_id, range_type="all", year=None, reference=None, currency=None):
        with self.repository.transaction(write=False):
            self.tokens.authorize(secret, account_id, "transfers:read")
            report = GetTransfersReportUseCase(self.repository).execute(
                account_id, range_type, year, reference or datetime.now(timezone.utc), currency)
            return {
                "lifetimeRec": report["lifetimeRec"], "lifetimeSent": report["lifetimeSent"],
                "lifetimeNet": report["lifetimeNet"], "totalCount": report["totalCount"],
                "items": [{"fecha": item["Fecha"], "dir": item["dir"], "total": item["Total"]}
                          for item in report["items"]],
            }

    def create_transfer(self, secret, account_id, key, data):
        with self.repository.transaction(legacy_transfer_backfill=False):
            token_id = self.tokens.authorize(secret, account_id, "transfers:write")
            destination = data.get("destination_account_id")
            self.tokens.authorize(secret, destination, "transfers:write")
            request_hash, replay = self._idempotent(token_id, account_id, key, "create_transfer", data)
            if replay:
                return replay
            known = {aid for aid, perms in self.tokens.grants(token_id).items() if "transfers:write" in perms}
            before = {aid: {m.id for m in self.repository.load(aid)}
                      for aid in dict.fromkeys((account_id, destination))}
            TransferBetweenAccountsUseCase(self.repository, self.ledger, known).execute({
                "origen": account_id, "destino": destination, "total": data["amount"],
                "fecha": data["occurred_at"], "subconcepto": data.get("subconcept"),
                "originCurrency": data.get("origin_currency"), "destinationCurrency": data.get("destination_currency"),
                "exchangeRate": data.get("exchange_rate"),
            })
            # Cada pata se identifica por su UUID real y su tipo, nunca por
            # la posición en la lista: en una cuenta MIXED ambas viven en
            # la misma cuenta.
            legs, used = [], set()
            for aid, leg_type in ((account_id, "Transferencia"), (destination, "Ingreso")):
                leg = next(m for m in self.repository.load(aid)
                           if m.id not in before[aid] and m.id not in used and m.type == leg_type)
                used.add(leg.id)
                legs.append({"account_id": aid, "id": str(leg.id), "version": self.tokens.version(leg.id)})
            link = next(m for m in self.repository.load(account_id) if str(m.id) == legs[0]["id"]).transfer_link_id
            self.tokens.audit(token_id, account_id, "transfer", link, "create", data.keys())
            self.tokens.remember(token_id, account_id, key, request_hash, {"legs": legs})
            return {"legs": legs}

    def _authorize_transfer_leg(self, secret, account_id, movement_id, permission):
        # La cuenta inicial se autoriza antes de leer la pata o la contraparte.
        token_id = self.tokens.authorize(secret, account_id, permission)
        idx, movement = self._find(account_id, movement_id)
        if movement.transfer_link_id is None:
            raise AgentAPIError(409, "protected_movement", "Este movimiento no es una pata de transferencia enlazada.")
        counterpart = self._find_counterpart(account_id, movement.transfer_link_id, exclude_id=movement.id)
        if counterpart is None:
            raise AgentAPIError(409, "protected_movement", "No se encuentra la otra pata de la transferencia.")
        self.tokens.authorize(secret, counterpart[0], permission)
        return token_id, idx, movement, counterpart

    def update_transfer(self, secret, account_id, movement_id, if_match, patch):
        with self.repository.transaction(legacy_transfer_backfill=False):
            token_id, idx, movement, _ = self._authorize_transfer_leg(
                secret, account_id, movement_id, "transfers:write")
            self._require_if_match(if_match, self.tokens.version(movement.id))
            data = {"idx": idx}
            if "occurred_at" in patch:
                data["fecha"] = patch["occurred_at"]
            if "subconcept" in patch:
                data["subconcepto"] = patch["subconcept"]
            EditMovementUseCase(self.repository, self.ledger).execute(account_id, data)
            self.tokens.audit(token_id, account_id, "transfer", movement.id, "update", patch.keys(),
                              movement_id=movement.id)
            return {"id": str(movement.id), "version": self.tokens.version(movement.id)}

    def delete_transfer(self, secret, account_id, movement_id, if_match):
        with self.repository.transaction(legacy_transfer_backfill=False):
            token_id, idx, movement, _ = self._authorize_transfer_leg(
                secret, account_id, movement_id, "transfers:delete")
            self._require_if_match(if_match, self.tokens.version(movement.id))
            DeleteMovementUseCase(self.repository, self.ledger).execute(account_id, idx)
            self.tokens.audit(token_id, account_id, "transfer", movement.id, "delete", ("id",),
                              movement_id=movement.id)

    # -- holdings -------------------------------------------------------------

    @staticmethod
    def _holding_json(holding):
        pnl = None
        if holding.close_price_usd is not None:
            proceeds = sale_proceeds(holding.shares, holding.close_price_usd, holding.sale_commission)
            pnl = round(proceeds - holding.capital_usd, 2)
        elif holding.current_price_usd is not None:
            pnl = round(holding.shares * round(holding.current_price_usd, 2) - holding.capital_usd, 2)
        return {
            "id": holding.id, "portfolio": holding.portfolio, "ticker": holding.ticker,
            "company": holding.company, "shares": holding.shares, "price": holding.price_usd,
            "capital": holding.capital_usd, "buy_commission": holding.buy_commission,
            "sale_commission": holding.sale_commission, "close_price": holding.close_price_usd,
            "current_price": holding.current_price_usd, "note": holding.note,
            "contributed_at": holding.contributed_at, "currency": holding.currency,
            "pnl": pnl, "version": _holding_version(holding),
        }

    def list_holdings(self, secret, account_id, currency=None):
        with self.repository.transaction(write=False):
            self.tokens.authorize(secret, account_id, "holdings:read")
            account = self.repository.get_account(account_id)
            currency = resolve_currency(account.currency, currency)
            return [self._holding_json(h) for h in in_currency(self.repository.list_portfolio_holdings(account_id), currency)
                    if h.close_price_usd is None]

    def closed_holdings(self, secret, account_id, currency=None):
        with self.repository.transaction(write=False):
            self.tokens.authorize(secret, account_id, "holdings:read")
            return ListClosedPortfolioHoldingsUseCase(self.repository).execute(account_id, currency)

    def get_holding(self, secret, account_id, holding_id):
        with self.repository.transaction(write=False):
            self.tokens.authorize(secret, account_id, "holdings:read")
            return self._holding_json(self._find_holding(account_id, holding_id))

    def portfolio_report(self, secret, account_id, range_type="all", year=None, reference=None, currency=None):
        with self.repository.transaction(write=False):
            self.tokens.authorize(secret, account_id, "holdings:read")
            return GetPortfolioReportUseCase(self.repository).execute(
                account_id, range_type, year, reference or datetime.now(timezone.utc), currency)

    def create_holding(self, secret, account_id, key, data):
        with self.repository.transaction(legacy_transfer_backfill=False):
            token_id = self.tokens.authorize(secret, account_id, "holdings:write")
            request_hash, replay = self._idempotent(token_id, account_id, key, "create_holding", data)
            if replay:
                return replay
            created = CreatePortfolioHoldingUseCase(self.repository, self.ledger).execute(account_id, {
                "portfolio": data["portfolio"], "ticker": data["ticker"], "company": data.get("company"),
                "shares": data.get("shares"), "price": data.get("price"), "capital": data.get("capital"),
                "buyCommission": data.get("buy_commission"), "fee": data.get("fee"),
                "fecha": data["occurred_at"], "currency": data.get("currency"),
            })
            holding = self._find_holding(account_id, created["id"])
            result = {"id": created["id"], "version": _holding_version(holding)}
            self.tokens.audit(token_id, account_id, "holding", holding.id, "create", data.keys())
            self.tokens.remember(token_id, account_id, key, request_hash, result)
            return result

    def update_holding(self, secret, account_id, holding_id, if_match, data):
        with self.repository.transaction(legacy_transfer_backfill=False):
            token_id = self.tokens.authorize(secret, account_id, "holdings:write")
            holding = self._find_holding(account_id, holding_id)
            self._require_if_match(if_match, _holding_version(holding))
            sale_keys = {"close_price", "sale_commission", "current_price", "note"}
            edit_keys = {"shares", "price", "capital", "ticker", "company", "buy_commission", "fee",
                         "contributed_at", "currency"}
            present_sale, present_edit = set(data) & sale_keys, set(data) & edit_keys
            if present_sale and present_edit:
                raise AgentAPIError(422, "validation_error",
                                    "Usa una única operación: edición de la compra o venta del lote.")
            if present_sale:
                UpdatePortfolioHoldingUseCase(self.repository, self.ledger).execute(account_id, holding_id, {
                    **({"closePrice": data["close_price"]} if "close_price" in data else {}),
                    **({"saleCommission": data["sale_commission"]} if "sale_commission" in data else {}),
                    **({"currentPrice": data["current_price"]} if "current_price" in data else {}),
                    **({"note": data["note"]} if "note" in data else {}),
                })
            elif present_edit:
                EditPortfolioHoldingUseCase(self.repository, self.ledger).execute(account_id, holding_id, {
                    **({"shares": data["shares"]} if "shares" in data else {}),
                    **({"price": data["price"]} if "price" in data else {}),
                    **({"capital": data["capital"]} if "capital" in data else {}),
                    **({"ticker": data["ticker"]} if "ticker" in data else {}),
                    **({"company": data["company"]} if "company" in data else {}),
                    **({"buyCommission": data["buy_commission"]} if "buy_commission" in data else {}),
                    **({"fee": data["fee"]} if "fee" in data else {}),
                    **({"contributedAt": data["contributed_at"]} if "contributed_at" in data else {}),
                    **({"currency": data["currency"]} if "currency" in data else {}),
                })
            else:
                raise AgentAPIError(422, "validation_error", "Envía al menos un campo editable.")
            updated = self._find_holding(account_id, holding_id)
            self.tokens.audit(token_id, account_id, "holding", holding.id, "update", data.keys())
            return {"id": holding_id, "version": _holding_version(updated)}

    def close_holding(self, secret, account_id, holding_id, if_match, data):
        with self.repository.transaction(legacy_transfer_backfill=False):
            token_id = self.tokens.authorize(secret, account_id, "holdings:write")
            holding = self._find_holding(account_id, holding_id)
            if holding.close_price_usd is not None:
                raise AgentAPIError(409, "protected_movement", "El lote ya está cerrado.")
            self._require_if_match(if_match, _holding_version(holding))
            result = UpdatePortfolioHoldingUseCase(self.repository, self.ledger).execute(account_id, holding_id, {
                "closePrice": data["close_price"], "saleCommission": data.get("sale_commission", 0),
                "fecha": data["occurred_at"],
            })
            updated = self._find_holding(account_id, holding_id)
            self.tokens.audit(token_id, account_id, "holding", holding.id, "close", data.keys())
            return {"id": holding_id, "version": _holding_version(updated), "proceeds": result.get("proceeds")}

    def _open_holding_ids(self, account_id, portfolio, ticker=None, currency=None):
        account = self.repository.get_account(account_id)
        currency = resolve_currency(account.currency, currency)
        return {h.id for h in in_currency(self.repository.list_portfolio_holdings(account_id), currency)
                if h.portfolio == portfolio and (ticker is None or h.ticker == ticker)
                and h.close_price_usd is None}

    def _verify_closed(self, account_id, expected_ids):
        closed = []
        for holding in self.repository.list_portfolio_holdings(account_id):
            if holding.id in expected_ids:
                if holding.close_price_usd is None:
                    raise AgentAPIError(409, "close_incomplete",
                                        "Algunas posiciones abiertas no quedaron cerradas; no se aplicó el cierre.")
                closed.append({"id": holding.id, "version": _holding_version(holding)})
        if len(closed) != len(expected_ids):
            raise AgentAPIError(409, "close_incomplete",
                                "Algunas posiciones abiertas no quedaron cerradas; no se aplicó el cierre.")
        return closed

    def close_portfolio(self, secret, account_id, key, data):
        with self.repository.transaction(legacy_transfer_backfill=False):
            token_id = self.tokens.authorize(secret, account_id, "holdings:write")
            request_hash, replay = self._idempotent(token_id, account_id, key, "close_portfolio", data)
            if replay:
                return replay
            expected = self._open_holding_ids(account_id, data["portfolio"], currency=data.get("currency"))
            result = ClosePortfolioUseCase(self.repository, self.ledger).execute(account_id, {
                "portfolio": data["portfolio"], "currency": data.get("currency"),
                "prices": [{"holdingId": item["holding_id"], "closePrice": item["close_price"],
                            "saleCommission": item.get("sale_commission", 0)} for item in data["prices"]],
                "fecha": data["occurred_at"],
            })
            result["closed_holdings"] = self._verify_closed(account_id, expected)
            self.tokens.audit(token_id, account_id, "portfolio", data["portfolio"], "close", data.keys())
            self.tokens.remember(token_id, account_id, key, request_hash, result)
            return result

    def close_position(self, secret, account_id, key, data):
        with self.repository.transaction(legacy_transfer_backfill=False):
            token_id = self.tokens.authorize(secret, account_id, "holdings:write")
            request_hash, replay = self._idempotent(token_id, account_id, key, "close_position", data)
            if replay:
                return replay
            expected = self._open_holding_ids(account_id, data["portfolio"], data["ticker"],
                                              currency=data.get("currency"))
            result = ClosePortfolioUseCase(self.repository, self.ledger).execute_position(account_id, {
                "portfolio": data["portfolio"], "ticker": data["ticker"], "currency": data.get("currency"),
                "closePrice": data["close_price"], "saleCommission": data.get("sale_commission", 0),
                "fecha": data["occurred_at"],
            })
            result["closed_holdings"] = self._verify_closed(account_id, expected)
            self.tokens.audit(token_id, account_id, "portfolio", f"{data['portfolio']}·{data['ticker']}",
                              "close", data.keys())
            self.tokens.remember(token_id, account_id, key, request_hash, result)
            return result

    def rename_portfolio(self, secret, account_id, key, data):
        with self.repository.transaction(legacy_transfer_backfill=False):
            token_id = self.tokens.authorize(secret, account_id, "holdings:write")
            request_hash, replay = self._idempotent(token_id, account_id, key, "rename_portfolio", data)
            if replay:
                return replay
            result = RenamePortfolioUseCase(self.repository, self.ledger).execute(
                account_id, {"portfolio": data["portfolio"], "newName": data["new_name"]})
            self.tokens.audit(token_id, account_id, "portfolio", data["new_name"], "rename", data.keys())
            self.tokens.remember(token_id, account_id, key, request_hash, result)
            return result

    # -- KPIs, consolidado e informe mensual ----------------------------------

    @staticmethod
    def _flat(result):
        # KPIResult/InvestmentKPIResult: los deltas son dataclasses de un campo.
        return {k: (v["diff"] if isinstance(v, dict) and set(v) == {"diff"} else v)
                for k, v in asdict(result).items()}

    def kpis(self, secret, account_id, kpi_type="mes", custom_range=None, currency=None, reference=None):
        with self.repository.transaction(write=False):
            self.tokens.authorize(secret, account_id, "kpis:read")
            account = self.repository.get_account(account_id)
            reference = reference or datetime.now(timezone.utc)
            if account.kind == AccountKind.INVESTMENT:
                result = GetInvestmentKPIsUseCase(self.repository, self.ledger).execute(
                    account_id, kpi_type, reference, currency)
            else:
                result = GetAccountKPIsUseCase(self.repository).execute(
                    account_id, kpi_type, reference, custom_range, currency)
            payload = self._flat(result)
            payload.update({"account_id": account_id, "kind": account.kind.value,
                            "currency": resolve_currency(account.currency, currency),
                            "period_type": kpi_type})
            return payload

    def consolidated_kpis(self, secret, currency, kpi_type="mes", custom_range=None, reference=None, fx_rates=None):
        with self.repository.transaction(write=False):
            token_id = self.tokens.authenticate(secret)
            grants = self.tokens.grants(token_id)
            authorized = {aid for aid, perms in grants.items() if "consolidated:read" in perms}
            if not authorized:
                raise AgentAPIError(403, "permission_denied",
                                    "El token no concede consolidated:read en ninguna cuenta.")
            if currency not in CURRENCIES:
                raise AgentAPIError(422, "validation_error", "La divisa destino debe ser EUR o USD.")
            sources = set()
            for account in self.repository.list_accounts():
                if account.id not in authorized:
                    continue
                sources.add(account.currency if account.currency != MIXED else None)
                sources.update(m.currency for m in self.repository.load(account.id))
            sources.discard(None)
            missing = sources - {currency} - set(fx_rates or {})
            if missing:
                raise AgentAPIError(422, "explicit_fx_required",
                                    f"Envía tasas explícitas en fx_rates para: {', '.join(sorted(missing))}.")
            result = GetConsolidatedKPIsUseCase(self.repository, _ExplicitFx(fx_rates or {})).execute(
                currency, kpi_type, reference or datetime.now(timezone.utc), custom_range,
                account_ids=authorized)
            payload = asdict(result)
            payload["desglose"] = [{
                "account_id": row["account_id"], "name": row["name"], "kind": row["kind"].value,
                "currency": row["currency"], "rate": row["rate"], "ingresos_cash": row["ingresos_cash"],
                "ingresos_pnl": row["ingresos_pnl"], "gastos_brutos": row["gastos_brutos"],
                "devoluciones": row["devoluciones"], "gastos": row["gastos"], "balance": row["balance"],
                "balance_convertido": row["balance_convertido"],
                "conciliacion": row["conciliacion"],
            } for row in payload["desglose"]]
            return payload

    def monthly(self, secret, account_id, month, currency=None):
        with self.repository.transaction(write=False):
            self.tokens.authorize(secret, account_id, "monthly:read")
            if not MONTH_RE.fullmatch(month or ""):
                raise AgentAPIError(422, "validation_error", "El mes debe tener formato AAAA-MM.")
            account = self.repository.get_account(account_id)
            if account.kind != AccountKind.CASH:
                raise AgentAPIError(422, "monthly_cash_only",
                                    "El informe mensual de gastos solo existe para cuentas CASH.")
            if account.currency == MIXED:
                currencies = CURRENCIES if currency is None else (resolve_currency(account.currency, currency),)
            else:
                currencies = (resolve_currency(account.currency, currency),)
            # Copias neutralizadas: el concepto/subconcepto de una pata enlazada
            # revelaría la contraparte. El servicio sigue viendo el enlace
            # para clasificar, pero la salida no lo expone (ni FX ni saldo).
            sanitized = []
            for m in self.repository.load(account_id):
                if m.transfer_link_id is not None or m.type == "Transferencia":
                    m = copy(m)
                    m.concept, m.subconcept, m.exchange_rate = "Transferencia", None, None
                sanitized.append(m)
            sections = []
            for c in currencies:
                section = monthly_expense_section(c, in_currency(sanitized, c), month)
                for entry in section.get("entries", []):
                    entry.pop("transfer_link_id", None)
                    entry.pop("exchange_rate", None)
                    entry.pop("saldo", None)
                for by_type in section.get("byType", []):
                    by_type.pop("currentRaw", None)
                    by_type.pop("previousRaw", None)
                sections.append(section)
            return {"account_id": account_id, "month": month, "sections": sections}
