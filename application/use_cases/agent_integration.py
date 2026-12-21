import hashlib
import json
import math

from application.agent_errors import AgentAPIError
from domain.services.currencies import in_currency, resolve_currency
from domain.services.expenses import expense_amount
from domain.services.ledger import LedgerService
from domain.services.portfolio_holdings import build_investment_ledger
from domain.value_objects import AccountKind

from .add_movement import AddMovementUseCase
from .edit_movement import EditMovementUseCase

ORDINARY_TYPES = {"Gasto", "Devolución", "Ingreso", "Nómina"}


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

    def balance(self, secret, account_id, currency=None):
        with self.repository.transaction(write=False):
            self.tokens.authorize(secret, account_id, "balances:read")
            account = self.repository.get_account(account_id)
            currency = resolve_currency(account.currency, currency)
            movements = in_currency(self.repository.load(account_id), currency)
            if account.kind == AccountKind.INVESTMENT:
                movements = build_investment_ledger(account_id, movements,
                                                    in_currency(self.repository.list_portfolio_holdings(account_id), currency),
                                                    self.ledger)
            return {"account_id": account_id, "currency": currency,
                    "balance": movements[-1].balance if movements else 0.0}

    def expenses(self, secret, account_id, date_from, date_to, currency=None):
        with self.repository.transaction(write=False):
            self.tokens.authorize(secret, account_id, "expenses:read")
            currency = resolve_currency(self.repository.get_account(account_id).currency, currency)
            totals = {}
            for m in in_currency(self.repository.load(account_id), currency):
                if m.type not in {"Gasto", "Devolución"}:
                    continue
                if date_from and m.occurred_at < date_from or date_to and m.occurred_at > date_to:
                    continue
                totals[m.concept] = totals.get(m.concept, 0) + expense_amount(m)
            return {"account_id": account_id, "currency": currency,
                    "total": round(sum(totals.values()), 2),
                    "concepts": [{"concept": c, "net_expense": round(v, 2)} for c, v in sorted(totals.items())]}

    @staticmethod
    def _data(data):
        mapping = {"type": "tipo", "concept": "concepto", "subconcept": "subconcepto",
                   "amount": "total", "occurred_at": "fecha", "currency": "currency"}
        return {mapping[k]: v for k, v in data.items()}

    def create(self, secret, account_id, key, data):
        with self.repository.transaction(legacy_transfer_backfill=False):
            token_id = self.tokens.authorize(secret, account_id, "movements:create")
            request_hash = hashlib.sha256(json.dumps(data, sort_keys=True, default=str).encode()).hexdigest()
            replay = self.tokens.replay(token_id, account_id, key, request_hash)
            if replay:
                return replay
            previous = {m.id for m in self.repository.load(account_id)}
            AddMovementUseCase(self.repository, self.ledger).execute(account_id, self._data(data))
            self._validate_amounts(account_id)
            movement = next(m for m in self.repository.load(account_id) if m.id not in previous)
            result = {"id": str(movement.id), "version": self.tokens.version(movement.id)}
            self.tokens.audit(token_id, account_id, movement.id, "create", data.keys())
            self.tokens.remember(token_id, account_id, key, request_hash, result)
            return result

    def update(self, secret, account_id, movement_id, if_match, patch):
        with self.repository.transaction(legacy_transfer_backfill=False):
            token_id = self.tokens.authorize(secret, account_id, "movements:update")
            idx, movement = self._find(account_id, movement_id)
            if movement.type not in ORDINARY_TYPES or movement.transfer_link_id is not None:
                raise AgentAPIError(409, "protected_movement", "Este movimiento se gestiona exclusivamente desde la aplicación local.")
            if if_match is None:
                raise AgentAPIError(428, "version_required", "Envía If-Match con el ETag obtenido al leer el movimiento.")
            if if_match != '"' + self.tokens.version(movement.id) + '"':
                raise AgentAPIError(412, "stale_version", "El ledger ha cambiado. Lee el movimiento y reaplica el cambio con su nuevo ETag; si falta movements:read, solicítalo al propietario.")
            data = {"tipo": movement.type, "concepto": movement.concept, "subconcepto": movement.subconcept,
                    "total": movement.amount, "fecha": movement.occurred_at, **self._data(patch), "idx": idx}
            EditMovementUseCase(self.repository, self.ledger).execute(account_id, data)
            self._validate_amounts(account_id)
            self._validate_refunds(account_id)
            self.tokens.audit(token_id, account_id, movement.id, "update", patch.keys())
            return {"id": str(movement.id), "version": self.tokens.version(movement.id)}

    def _validate_amounts(self, account_id):
        if any(not math.isfinite(m.amount) or not math.isfinite(m.balance) for m in self.repository.load(account_id)):
            raise AgentAPIError(422, "amount_overflow", "El importe provoca un desbordamiento del ledger; reduce la cantidad.")

    def _validate_refunds(self, account_id):
        movements = self.repository.load(account_id)
        account = self.repository.get_account(account_id)
        for movement in movements:
            if movement.type == "Devolución":
                self.ledger.validate_type_and_concept(account.kind, movements, movement.type,
                                                     movement.concept, movement.subconcept, exclude_id=movement.id,
                                                     currency=movement.currency)
