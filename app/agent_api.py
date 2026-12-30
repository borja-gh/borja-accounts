import json
import math
from datetime import datetime
from types import SimpleNamespace
from typing import Annotated, Literal
from uuid import UUID

from fastapi import Depends, FastAPI, Header, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import HTMLResponse, JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from application.agent_errors import AgentAPIError
from application.use_cases.agent_integration import AgentIntegration
from domain.exceptions import DomainError
from domain.services.currencies import CURRENCIES
from infrastructure.persistence.sqlite.agent_tokens import AgentTokenRepository

from .openapi_docs import build_openapi, filter_openapi_for_token

Permission = Literal[
    "movements:read", "movements:create", "movements:update", "movements:delete",
    "balances:read", "expenses:read",
    "budgets:read", "budgets:write", "budgets:delete",
    "transfers:read", "transfers:write", "transfers:delete",
    "holdings:read", "holdings:write",
    "kpis:read", "consolidated:read", "monthly:read",
]
MovementType = Literal["Gasto", "Devolución", "Ingreso", "Nómina"]
Currency = Literal["EUR", "USD"]
ETAG_HEADER = {"ETag": {"description": "Versión fuerte entre comillas para If-Match.", "schema": {"type": "string"}}}


class ErrorDetail(BaseModel):
    code: str
    message: str


class ErrorResponse(BaseModel):
    error: ErrorDetail


class AccountResponse(BaseModel):
    id: str
    name: str
    kind: Literal["CASH", "INVESTMENT"]
    currency: str
    permissions: list[Permission]


class MovementResponse(BaseModel):
    id: UUID
    occurred_at: datetime
    type: str
    concept: str | None
    subconcept: str | None
    amount: float
    currency: Currency
    editable: bool
    version: str


class MovementPage(BaseModel):
    items: list[MovementResponse]
    total: int
    offset: int
    limit: int


class MovementReceipt(BaseModel):
    id: UUID
    version: str


class MovementConcept(BaseModel):
    concept: str
    subconcepts: list[str]


class MovementConceptsByType(BaseModel):
    type: str
    concepts: list[MovementConcept]


class BalanceResponse(BaseModel):
    account_id: str
    currency: str
    balance: float
    at: datetime | None = None


class ExpenseConcept(BaseModel):
    concept: str
    net_expense: float


class ExpenseResponse(BaseModel):
    account_id: str
    currency: str
    total: float
    concepts: list[ExpenseConcept]


def local_datetime(value):
    if value is not None and (value.tzinfo is not None or not 1900 <= value.year <= 2200):
        raise ValueError("Usa fecha y hora locales sin zona, entre 1900 y 2200.")
    return value


class MovementPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)
    type: MovementType | None = None
    concept: str | None = Field(default=None, min_length=1, max_length=500)
    subconcept: str | None = Field(default=None, max_length=500)
    amount: float | None = Field(default=None, gt=0)
    currency: Currency | None = None
    occurred_at: datetime | None = None

    _date = field_validator("occurred_at")(local_datetime)

    @field_validator("amount", mode="before")
    @classmethod
    def numeric_amount(cls, value):
        if isinstance(value, bool):
            raise ValueError("El importe debe ser numérico.")
        return value

    @model_validator(mode="after")
    def provided_values(self):
        if not self.model_fields_set:
            raise ValueError("Envía al menos un campo.")
        for field in self.model_fields_set - {"subconcept"}:
            if getattr(self, field) is None:
                raise ValueError(f"{field} no admite null.")
        return self


class MovementCreate(MovementPatch):
    type: MovementType
    concept: str = Field(min_length=1, max_length=500)
    amount: float = Field(gt=0)
    occurred_at: datetime


# -- presupuestos ------------------------------------------------------------

class BudgetResponse(BaseModel):
    id: int
    account_id: str
    period_type: Literal["month", "year"]
    year: int
    month: int
    amount: float
    currency: Currency | None = None
    version: str


class BudgetCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)
    period_type: Literal["month", "year"] = Field(examples=["month"])
    year: int = Field(ge=1, le=9998, examples=[2025])
    month: int = Field(default=0, ge=0, le=12, examples=[1])
    amount: float = Field(ge=0, examples=[500.0])
    currency: Currency | None = None


class BudgetPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    amount: float = Field(ge=0)


class BudgetStatusResponse(BaseModel):
    periodType: Literal["month", "year"]
    year: int
    month: int
    budgetId: int | None
    budget: float | None
    spent: float
    remaining: float | None
    percentage: float | None
    overBudget: bool


# -- transferencias -----------------------------------------------------------

class TransferItem(BaseModel):
    fecha: str
    dir: Literal["in", "out"]
    total: float


class TransfersResponse(BaseModel):
    lifetimeRec: float
    lifetimeSent: float
    lifetimeNet: float
    totalCount: int
    items: list[TransferItem]


class TransferCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)
    destination_account_id: str = Field(min_length=1, max_length=200, examples=["other"])
    amount: float = Field(gt=0, examples=[20.0])
    occurred_at: datetime = Field(examples=["2025-01-04T10:00:00"])
    origin_currency: Currency | None = None
    destination_currency: Currency | None = None
    exchange_rate: float | None = Field(default=None, gt=0)
    subconcept: str | None = Field(default=None, max_length=500)

    _date = field_validator("occurred_at")(local_datetime)


class TransferPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)
    occurred_at: datetime | None = None
    subconcept: str | None = Field(default=None, max_length=500)

    _date = field_validator("occurred_at")(local_datetime)

    @model_validator(mode="after")
    def provided_values(self):
        if not self.model_fields_set:
            raise ValueError("Envía al menos un campo.")
        if "occurred_at" in self.model_fields_set and self.occurred_at is None:
            raise ValueError("occurred_at no admite null.")
        return self


class TransferLeg(BaseModel):
    account_id: str
    id: UUID
    version: str


class TransferReceipt(BaseModel):
    legs: list[TransferLeg]


# -- holdings -----------------------------------------------------------------

class HoldingResponse(BaseModel):
    id: int
    portfolio: str
    ticker: str
    company: str
    shares: float
    price: float
    capital: float
    buy_commission: float
    sale_commission: float
    close_price: float | None
    current_price: float | None
    note: str | None
    contributed_at: str
    currency: str | None
    pnl: float | None
    version: str


class ClosedHoldingResponse(BaseModel):
    id: int
    portfolio: str
    ticker: str
    company: str
    shares: float
    avgPrice: float
    capital: float
    closePrice: float | None
    proceeds: float
    buyCommission: float
    saleCommission: float
    pnl: float
    pnlPct: float | None
    contributedAt: str
    closedAt: str | None
    currency: str | None


class HoldingCreate(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)
    portfolio: str = Field(min_length=1, max_length=200, examples=["Synthetic portfolio"])
    ticker: str = Field(min_length=1, max_length=50, examples=["SYN"])
    company: str | None = Field(default=None, max_length=200)
    shares: float | None = Field(default=None, gt=0)
    price: float | None = Field(default=None, gt=0)
    capital: float | None = Field(default=None, gt=0)
    buy_commission: float | None = Field(default=None, ge=0)
    fee: float | None = Field(default=None, ge=0)
    occurred_at: datetime = Field(examples=["2025-01-02T10:00:00"])
    currency: Currency | None = None

    _date = field_validator("occurred_at")(local_datetime)


class HoldingPatch(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)
    shares: float | None = Field(default=None, gt=0)
    price: float | None = Field(default=None, gt=0)
    capital: float | None = Field(default=None, gt=0)
    ticker: str | None = Field(default=None, min_length=1, max_length=50)
    company: str | None = Field(default=None, max_length=200)
    buy_commission: float | None = Field(default=None, ge=0)
    fee: float | None = Field(default=None, ge=0)
    contributed_at: datetime | None = None
    currency: Currency | None = None
    close_price: float | None = Field(default=None, ge=0)
    sale_commission: float | None = Field(default=None, ge=0)
    current_price: float | None = Field(default=None, ge=0)
    note: str | None = Field(default=None, max_length=500)

    _date = field_validator("contributed_at")(local_datetime)

    @model_validator(mode="after")
    def provided_values(self):
        if not self.model_fields_set:
            raise ValueError("Envía al menos un campo.")
        return self


class HoldingReceipt(BaseModel):
    id: int
    version: str


class HoldingClose(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    close_price: float = Field(ge=0, examples=[121.0])
    sale_commission: float = Field(default=0, ge=0)
    occurred_at: datetime = Field(examples=["2025-01-04T10:00:00"])

    _date = field_validator("occurred_at")(local_datetime)


class HoldingCloseReceipt(BaseModel):
    id: int
    version: str
    proceeds: float | None = None


class ClosePriceItem(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    holding_id: int = Field(examples=[1])
    close_price: float = Field(ge=0)
    sale_commission: float = Field(default=0, ge=0)


class PortfolioClose(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)
    portfolio: str = Field(min_length=1, examples=["Synthetic portfolio"])
    prices: list[ClosePriceItem] = Field(min_length=1)
    occurred_at: datetime = Field(examples=["2025-01-04T10:00:00"])
    currency: Currency | None = None

    _date = field_validator("occurred_at")(local_datetime)


class PositionClose(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)
    portfolio: str = Field(min_length=1)
    ticker: str = Field(min_length=1)
    close_price: float = Field(ge=0)
    sale_commission: float = Field(default=0, ge=0)
    occurred_at: datetime = Field(examples=["2025-01-04T10:00:00"])
    currency: Currency | None = None

    _date = field_validator("occurred_at")(local_datetime)


class PortfolioRename(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False, str_strip_whitespace=True)
    portfolio: str = Field(min_length=1)
    new_name: str = Field(min_length=1)


# -- informes de cartera ------------------------------------------------------

class PortfolioHoldingSummary(BaseModel):
    id: int
    ticker: str
    company: str
    shares: float
    avgPrice: float
    capital: float
    buyCommission: float
    saleCommission: float
    closePrice: float | None = None
    currentPrice: float | None = None
    pnl: float | None = None
    pnlPct: float | None = None
    note: str | None = None


class OpenPositionResponse(BaseModel):
    concepto: str
    fi: str
    invertido: float
    pnl: float | None = None
    pnlPct: float | None = None
    holdings: list[PortfolioHoldingSummary] = []


class ClosedPositionResponse(BaseModel):
    Concepto: str
    fi: str
    fr: str
    invertido: float
    devuelto: float
    bal: float
    roi: float
    balH: float
    roiH: float


class PortfolioReportResponse(BaseModel):
    totalInv: float
    totalCarteras: int
    totalPnL: float
    totalRoi: float
    closedCount: int
    openCount: int
    openTotal: float
    openPositions: list[OpenPositionResponse]
    closedPositions: list[ClosedPositionResponse]


class ClosedHoldingVersion(BaseModel):
    id: int
    version: str


class ClosePortfolioResult(BaseModel):
    ok: bool
    portfolio: str
    closed: int
    closed_holdings: list[ClosedHoldingVersion]


class ClosePositionResult(BaseModel):
    ok: bool
    portfolio: str
    ticker: str
    closed: int
    shares: float
    closed_holdings: list[ClosedHoldingVersion]


class PortfolioRenameResult(BaseModel):
    ok: bool
    portfolio: str
    holdings: int


# -- KPIs ---------------------------------------------------------------------

class AccountKpiResponse(BaseModel):
    account_id: str
    kind: Literal["CASH", "INVESTMENT"]
    currency: str
    period_type: str
    saldo: float
    ingresos: float | None = None
    ingresos_delta: float | None = None
    gastos: float | None = None
    gastos_delta: float | None = None
    gastos_brutos: float | None = None
    gastos_brutos_delta: float | None = None
    devoluciones: float | None = None
    devoluciones_delta: float | None = None
    balance: float | None = None
    balance_delta: float | None = None
    saldo_preventa: float | None = None
    caja: float | None = None
    aportado: float | None = None
    aportado_delta: float | None = None
    en_carteras: float | None = None
    en_carteras_count: int | None = None
    pnl: float | None = None
    pnl_delta: float | None = None


class ConciliacionResponse(BaseModel):
    saldo_inicial: float
    transferencias_entrantes: float
    transferencias_salientes: float
    otros: float
    saldo_final: float


class DesgloseRowResponse(BaseModel):
    account_id: str
    name: str
    kind: Literal["CASH", "INVESTMENT"]
    currency: str
    rate: float
    ingresos_cash: float
    ingresos_pnl: float
    gastos_brutos: float
    devoluciones: float
    gastos: float
    balance: float
    balance_convertido: float
    conciliacion: ConciliacionResponse


class HistoricalAverageResponse(BaseModel):
    periods: int
    from_ym: str
    to_ym: str
    ingresos: float
    gastos: float
    balance: float
    ingresos_delta: float
    gastos_delta: float
    balance_delta: float


class ConsolidatedKpisResponse(BaseModel):
    currency: str
    ingresos: float
    ingresos_cash: float
    ingresos_pnl: float
    gastos: float
    balance: float
    ingresos_delta: float
    ingresos_cash_delta: float
    ingresos_pnl_delta: float
    gastos_delta: float
    gastos_brutos: float
    gastos_brutos_delta: float
    devoluciones: float
    devoluciones_delta: float
    balance_delta: float
    historical_average: HistoricalAverageResponse | None = None
    desglose: list[DesgloseRowResponse]


# -- informe mensual ----------------------------------------------------------

class MonthlySummary(BaseModel):
    ingresos: float
    gastosBrutos: float
    devoluciones: float
    gastosNetos: float
    balance: float


class MonthlyByTypeDetail(BaseModel):
    concepto: str
    subconcepto: str | None = None
    current: float
    previous: float
    difference: float


class MonthlyByTypeConcept(BaseModel):
    concepto: str
    current: float
    previous: float
    difference: float
    details: list[MonthlyByTypeDetail]


class MonthlyByType(BaseModel):
    label: str
    current: float
    previous: float
    difference: float
    conceptos: list[MonthlyByTypeConcept]


class MonthlyEntry(BaseModel):
    fecha: str
    tipo: str
    concepto: str
    subconcepto: str | None = None
    importe: float


class MonthlyReconciliation(BaseModel):
    saldoInicial: float
    resultado: float
    transferenciasEntrantes: float
    transferenciasSalientes: float
    transferencias: float
    otros: float
    saldoFinal: float


class MonthlyDiscrepancy(BaseModel):
    fecha: str
    tipo: str
    concepto: str
    esperado: float
    registrado: float


class MonthlyCheck(BaseModel):
    variacion: float
    extracto: float
    diferencia: float
    estado: str
    discrepancias: list[MonthlyDiscrepancy]


class MonthlySection(BaseModel):
    currency: str
    month: str
    previous: str
    summary: MonthlySummary
    previousSummary: MonthlySummary
    byType: list[MonthlyByType]
    entries: list[MonthlyEntry]
    reconciliation: MonthlyReconciliation
    previousReconciliation: MonthlyReconciliation
    check: MonthlyCheck
    previousCheck: MonthlyCheck


class MonthlyReportResponse(BaseModel):
    account_id: str
    month: str
    sections: list[MonthlySection]


def install_error_handlers(app):
    @app.exception_handler(AgentAPIError)
    async def agent_error(request: Request, exc: AgentAPIError):
        headers = {"WWW-Authenticate": "Bearer"} if exc.status == 401 else {}
        return JSONResponse({"error": {"code": exc.code, "message": exc.message}}, exc.status, headers=headers)

    @app.exception_handler(DomainError)
    async def domain_error(request: Request, exc: DomainError):
        return JSONResponse({"error": {"code": "business_rule", "message": str(exc)}}, exc.status_code)

    @app.exception_handler(RequestValidationError)
    async def invalid_request(request: Request, exc: RequestValidationError):
        messages = [".".join(map(str, e["loc"])) + ": " + e["msg"] for e in exc.errors()]
        return JSONResponse({"error": {"code": "validation_error", "message": "; ".join(messages)}}, 422)


def _parse_fx_rates(raw):
    if raw is None:
        return None
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        raise AgentAPIError(422, "validation_error", "fx_rates debe ser un objeto JSON de divisa a tasa.")
    if not isinstance(parsed, dict) or any(
        source not in CURRENCIES or not isinstance(rate, (int, float)) or isinstance(rate, bool)
        or not math.isfinite(rate) or rate <= 0 for source, rate in parsed.items()
    ):
        raise AgentAPIError(422, "validation_error",
                            "fx_rates admite solo EUR o USD como clave y tasas finitas mayores que cero.")
    return parsed


_DOCS_HTML = """<!doctype html>
<html lang="es"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Borja Accounts — API de agentes</title>
<style>body{font-family:system-ui,sans-serif;margin:2rem auto;max-width:60rem;padding:0 1rem;line-height:1.5}code{overflow-wrap:anywhere}form{display:flex;gap:.5rem;flex-wrap:wrap}input[type=password]{flex:1;min-width:12rem;padding:.5rem}button{padding:.5rem 1rem}h2{margin-top:2rem}.op{border:1px solid #ccc;border-radius:.5rem;padding:.75rem 1rem;margin:.75rem 0}.op p{margin:.25rem 0}.method{font-weight:700;text-transform:uppercase}</style>
</head><body>
<h1>Borja Accounts — API de agentes</h1>
<p>Introduce un token vigente. El token solo se usa en esta pestaña para consultar el contrato filtrado; no se guarda ni se incluye en la URL.</p>
<form id="form"><label>Token <input type="password" id="token" autocomplete="off" required></label><button type="submit">Cargar documentación</button></form>
<p id="error" role="alert"></p>
<main id="docs"></main>
<script>
let requestId = 0;
document.getElementById('form').addEventListener('submit', async (event) => {
  event.preventDefault();
  const current = ++requestId;
  const input = document.getElementById('token');
  const token = input.value;
  input.value = '';
  const output = document.getElementById('docs');
  const error = document.getElementById('error');
  error.textContent = ''; output.textContent = '';
  const response = await fetch('openapi.json', {headers: {Authorization: 'Bearer ' + token}, cache: 'no-store'});
  if (current !== requestId) return;
  if (!response.ok) { error.textContent = 'Token no válido o caducado. Revisa el token e inténtalo de nuevo.'; return; }
  const schema = await response.json();
  if (current !== requestId) return;
  const groups = {};
  for (const [path, methods] of Object.entries(schema.paths || {})) {
    for (const [method, operation] of Object.entries(methods)) {
      const tag = (operation.tags && operation.tags[0]) || 'Sin grupo';
      (groups[tag] = groups[tag] || []).push({method, path, ...operation});
    }
  }
  for (const [tag, operations] of Object.entries(groups)) {
    const heading = document.createElement('h2'); heading.textContent = tag; output.appendChild(heading);
    for (const operation of operations) {
      const article = document.createElement('article'); article.className = 'op';
      const title = document.createElement('p');
      title.innerHTML = '';
      const method = document.createElement('span'); method.className = 'method'; method.textContent = operation.method;
      const path = document.createElement('code'); path.textContent = operation.path;
      title.append(method, ' ', path); article.appendChild(title);
      if (operation.summary) { const s = document.createElement('p'); s.textContent = operation.summary; article.appendChild(s); }
      if (operation.description) { const d = document.createElement('p'); d.textContent = operation.description; article.appendChild(d); }
      output.appendChild(article);
    }
  }
});
</script></body></html>"""


def create_agent_api(repository):
    api = FastAPI(
        title="Borja Accounts — API de agentes", version="0.4.1", openapi_url=None, docs_url=None, redoc_url=None,
        description=("API de integración con grants explícitos por cuenta. Authorization: Bearer. "
                     "Fechas locales sin zona. Las lecturas no modifican datos. Los movimientos no incluyen saldo "
                     "y las transferencias ocultan concepto y subconcepto de la contraparte. "
                     "Las escrituras devuelven únicamente UUID y versión, salvo transferencias y cierres, "
                     "que identifican cada pata o lote afectado. Cada escritura del ledger puede invalidar "
                     "los ETag de toda la cuenta. La venta parcial de un lote no está disponible: solo el "
                     "cierre total de un lote, de un ticker o de una cartera."),
    )
    install_error_handlers(api)
    integration = AgentIntegration(repository, AgentTokenRepository(repository))
    bearer = HTTPBearer(auto_error=False, scheme_name="AgentBearer")

    def secret(credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(bearer)]):
        if credentials is None:
            raise AgentAPIError(401, "invalid_token", "Envía Authorization: Bearer con un token vigente.")
        return credentials.credentials

    Secret = Annotated[str, Depends(secret)]

    def dates(date_from, date_to):
        try:
            local_datetime(date_from)
            local_datetime(date_to)
            if date_from and date_to and date_from > date_to:
                raise ValueError("date_from debe ser anterior o igual a date_to.")
        except ValueError as exc:
            raise AgentAPIError(422, "invalid_date_range", str(exc)) from exc

    def receipt(response, result):
        response.headers["ETag"] = '"' + result["version"] + '"'
        response.headers["Cache-Control"] = "no-store"
        return result

    def receipt_status(response, result, status_code):
        response.status_code = status_code
        return receipt(response, result)

    @api.middleware("http")
    async def no_store(request, call_next):
        response = await call_next(request)
        if request.url.path.endswith("/openapi.json") or request.url.path.rstrip("/").endswith("/docs"):
            response.headers["Cache-Control"] = "private, no-store"
            response.headers["Vary"] = "Authorization"
        else:
            response.headers["Cache-Control"] = "no-store"
        return response

    @api.get("/openapi.json", include_in_schema=False)
    def openapi_json(token: Secret):
        snapshot = integration.accounts(token)
        grants = {entry["id"]: entry["permissions"] for entry in snapshot}
        accounts_by_id = {entry["id"]: SimpleNamespace(kind=entry["kind"], currency=entry["currency"])
                          for entry in snapshot}
        schema = filter_openapi_for_token(build_openapi(api), grants, accounts_by_id)
        return JSONResponse(schema, headers={"Cache-Control": "private, no-store", "Vary": "Authorization"})

    @api.get("/docs", include_in_schema=False)
    def docs():
        return HTMLResponse(_DOCS_HTML, headers={"Cache-Control": "private, no-store", "Vary": "Authorization"})

    @api.get("/accounts", operation_id="listGrantedAccounts", response_model=list[AccountResponse])
    def accounts(token: Secret):
        return integration.accounts(token)

    @api.get("/accounts/{account_id}/movements", operation_id="listMovements", response_model=MovementPage)
    def movements(account_id: str, token: Secret, offset: int = Query(0, ge=0), limit: int = Query(50, ge=1, le=200),
                  date_from: datetime | None = None, date_to: datetime | None = None,
                  type: str | None = None, concept: str | None = None, currency: Currency | None = None):
        dates(date_from, date_to)
        return integration.movements(token, account_id, offset=offset, limit=limit, date_from=date_from,
                                     date_to=date_to, movement_type=type, concept=concept, currency=currency)

    @api.get("/accounts/{account_id}/movements/{movement_id}", operation_id="getMovement", response_model=MovementResponse,
             responses={200: {"headers": ETAG_HEADER}})
    def movement(account_id: str, movement_id: UUID, token: Secret, response: Response):
        return receipt(response, integration.movement(token, account_id, movement_id))

    @api.get("/accounts/{account_id}/concepts", operation_id="listMovementConcepts",
             response_model=list[MovementConceptsByType])
    def concepts(account_id: str, token: Secret, type: str | None = None, currency: Currency | None = None):
        """Lista conceptos y subconceptos del histórico por tipo. Requiere movements:read en la cuenta.
        El filtro type es exacto. Los movimientos de transferencia se excluyen.
        """
        return integration.concepts(token, account_id, type, currency)

    @api.get("/accounts/{account_id}/balance", operation_id="getAccountBalance", response_model=BalanceResponse)
    def balance(account_id: str, token: Secret, currency: Currency | None = None, at: datetime | None = None):
        """Saldo nativo, o saldo a la fecha `at` si se envía (inclusivo). Requiere balances:read."""
        return integration.balance(token, account_id, currency, at=at)

    @api.get("/accounts/{account_id}/expenses", operation_id="getNetExpenses", response_model=ExpenseResponse)
    def expenses(account_id: str, token: Secret, date_from: datetime | None = None, date_to: datetime | None = None,
                 currency: Currency | None = None):
        """Gasto neto por concepto en la moneda seleccionada. En cuentas CASH, las salidas
        `Transferencia` sin enlace se computan como gasto y se agrupan bajo la etiqueta fija
        `Transferencias externas`, sin revelar conceptos ni subconceptos. Las transferencias
        enlazadas son neutras y las salidas sin enlace de cuentas INVESTMENT no son gasto.
        """
        dates(date_from, date_to)
        return integration.expenses(token, account_id, date_from, date_to, currency)

    @api.post("/accounts/{account_id}/movements", operation_id="createMovement", response_model=MovementReceipt, status_code=201,
              responses={201: {"headers": ETAG_HEADER}})
    def create(account_id: str, body: MovementCreate, token: Secret, response: Response,
               idempotency_key: str = Header(min_length=1, max_length=200)):
        """Idempotency-Key es obligatoria, aislada por token y cuenta. Repetir el mismo cuerpo devuelve el recibo original."""
        result = integration.create(token, account_id, idempotency_key, body.model_dump(exclude_unset=True))
        return receipt(response, result)

    @api.patch("/accounts/{account_id}/movements/{movement_id}", operation_id="updateMovement", response_model=MovementReceipt,
               responses={200: {"headers": ETAG_HEADER}})
    def update(account_id: str, movement_id: UUID, body: MovementPatch, token: Secret, response: Response,
               if_match: str | None = Header(default=None)):
        """If-Match exige un ETag fuerte exacto."""
        result = integration.update(token, account_id, movement_id, if_match, body.model_dump(exclude_unset=True))
        return receipt(response, result)

    @api.delete("/accounts/{account_id}/movements/{movement_id}", operation_id="deleteMovement",
                status_code=204, responses={204: {"description": "Borrado, sin cuerpo."}})
    def delete(account_id: str, movement_id: UUID, token: Secret,
               if_match: str | None = Header(default=None)):
        """Borra un movimiento ordinario. Requiere movements:delete e If-Match. Las patas de
        transferencia, las aperturas y los movimientos ligados a lotes devuelven 409."""
        integration.delete_movement(token, account_id, movement_id, if_match)
        return Response(status_code=204)

    # -- presupuestos ---------------------------------------------------------

    @api.get("/accounts/{account_id}/budgets", operation_id="listBudgets", response_model=list[BudgetResponse])
    def list_budgets(account_id: str, token: Secret, currency: Currency | None = None):
        """Presupuestos CASH de la cuenta. Requiere budgets:read."""
        return integration.list_budgets(token, account_id, currency)

    @api.get("/accounts/{account_id}/budgets/status", operation_id="getBudgetStatus", response_model=BudgetStatusResponse)
    def budget_status(account_id: str, token: Secret, period_type: Literal["month", "year"] = "month",
                      year: int | None = None, month: int | None = None, currency: Currency | None = None,
                      reference: datetime | None = None):
        """Estado de un presupuesto (gastado, restante, porcentaje). Requiere budgets:read."""
        return integration.budget_status(token, account_id, period_type, year, month, reference, currency)

    @api.get("/accounts/{account_id}/budgets/{budget_id}", operation_id="getBudget", response_model=BudgetResponse,
             responses={200: {"headers": ETAG_HEADER}})
    def get_budget(account_id: str, budget_id: int, token: Secret, response: Response,
                   currency: Currency | None = None):
        result = integration.get_budget(token, account_id, budget_id, currency)
        return receipt(response, result)

    @api.post("/accounts/{account_id}/budgets", operation_id="createBudget", response_model=BudgetResponse, status_code=201,
              responses={201: {"headers": ETAG_HEADER}})
    def create_budget(account_id: str, body: BudgetCreate, token: Secret, response: Response,
                      idempotency_key: str = Header(min_length=1, max_length=200)):
        """Alta de un presupuesto nuevo. Requiere budgets:write e Idempotency-Key. Si ya existe
        uno para ese periodo y divisa, devuelve 409: edítalo con PATCH e If-Match."""
        return receipt_status(response, integration.create_budget(
            token, account_id, idempotency_key, body.model_dump(exclude_unset=True)), 201)

    @api.patch("/accounts/{account_id}/budgets/{budget_id}", operation_id="updateBudget", response_model=BudgetResponse,
               responses={200: {"headers": ETAG_HEADER}})
    def update_budget(account_id: str, budget_id: int, body: BudgetPatch, token: Secret, response: Response,
                      if_match: str | None = Header(default=None)):
        """Cambia solo el importe. Requiere budgets:write e If-Match."""
        result = integration.update_budget(token, account_id, budget_id, if_match, body.model_dump(exclude_unset=True))
        return receipt(response, result)

    @api.delete("/accounts/{account_id}/budgets/{budget_id}", operation_id="deleteBudget",
                status_code=204, responses={204: {"description": "Borrado, sin cuerpo."}})
    def delete_budget(account_id: str, budget_id: int, token: Secret,
                      if_match: str | None = Header(default=None)):
        """Requiere budgets:delete e If-Match."""
        integration.delete_budget(token, account_id, budget_id, if_match)
        return Response(status_code=204)

    # -- transferencias -------------------------------------------------------

    @api.get("/accounts/{account_id}/transfers", operation_id="listTransfers", response_model=TransfersResponse)
    def list_transfers(account_id: str, token: Secret, range: str = Query("all", alias="range"),
                       year: int | None = None, currency: Currency | None = None,
                       reference: datetime | None = None):
        """Transferencias enlazadas de la cuenta, sin etiquetas de contraparte. Requiere transfers:read."""
        return integration.list_transfers(token, account_id, range, year, reference, currency)

    @api.post("/accounts/{account_id}/transfers", operation_id="createTransfer", response_model=TransferReceipt, status_code=201)
    def create_transfer(account_id: str, body: TransferCreate, token: Secret,
                        idempotency_key: str = Header(min_length=1, max_length=200)):
        """Crea ambas patas en una transacción. Requiere transfers:write en origen y destino e Idempotency-Key.
        Si las divisas difieren, exchange_rate es obligatorio y explícito: no se consulta ningún mercado."""
        return integration.create_transfer(token, account_id, idempotency_key, body.model_dump(exclude_unset=True))

    @api.patch("/accounts/{account_id}/transfers/{movement_id}", operation_id="updateTransfer",
               response_model=MovementReceipt, responses={200: {"headers": ETAG_HEADER}})
    def update_transfer(account_id: str, movement_id: UUID, body: TransferPatch, token: Secret, response: Response,
                        if_match: str | None = Header(default=None)):
        """Edita fecha o subconcepto de ambas patas. Requiere transfers:write en ambas cuentas e If-Match.
        El importe, la divisa y el tipo no se pueden cambiar: borra y recrea la transferencia."""
        result = integration.update_transfer(token, account_id, movement_id, if_match,
                                             body.model_dump(exclude_unset=True))
        return receipt(response, result)

    @api.delete("/accounts/{account_id}/transfers/{movement_id}", operation_id="deleteTransfer",
                status_code=204, responses={204: {"description": "Borrado, sin cuerpo."}})
    def delete_transfer(account_id: str, movement_id: UUID, token: Secret,
                        if_match: str | None = Header(default=None)):
        """Borra ambas patas en una transacción. Requiere transfers:delete en ambas cuentas e If-Match."""
        integration.delete_transfer(token, account_id, movement_id, if_match)
        return Response(status_code=204)

    # -- holdings --------------------------------------------------------------

    @api.get("/accounts/{account_id}/holdings", operation_id="listHoldings", response_model=list[HoldingResponse])
    def list_holdings(account_id: str, token: Secret, currency: Currency | None = None):
        """Lotes abiertos con comisión de compra y de venta separadas. Requiere holdings:read."""
        return integration.list_holdings(token, account_id, currency)

    @api.get("/accounts/{account_id}/holdings/closed", operation_id="listClosedHoldings",
             response_model=list[ClosedHoldingResponse])
    def closed_holdings(account_id: str, token: Secret, currency: Currency | None = None):
        """Lotes cerrados con importe vendido, comisiones separadas y PnL. Requiere holdings:read."""
        return integration.closed_holdings(token, account_id, currency)

    @api.get("/accounts/{account_id}/portfolio", operation_id="getPortfolioReport",
             response_model=PortfolioReportResponse)
    def portfolio_report(account_id: str, token: Secret, range: str = Query("all", alias="range"),
                         year: int | None = None, currency: Currency | None = None,
                         reference: datetime | None = None):
        """Informe de carteras: abiertas por cartera y cerradas con PnL. Requiere holdings:read."""
        return integration.portfolio_report(token, account_id, range, year, reference, currency)

    @api.get("/accounts/{account_id}/holdings/{holding_id}", operation_id="getHolding", response_model=HoldingResponse,
             responses={200: {"headers": ETAG_HEADER}})
    def get_holding(account_id: str, holding_id: int, token: Secret, response: Response):
        return receipt(response, integration.get_holding(token, account_id, holding_id))

    @api.post("/accounts/{account_id}/holdings", operation_id="createHolding", response_model=HoldingReceipt,
              status_code=201, responses={201: {"headers": ETAG_HEADER}})
    def create_holding(account_id: str, body: HoldingCreate, token: Secret, response: Response,
                       idempotency_key: str = Header(min_length=1, max_length=200)):
        """Alta de lote (compra a coste, sin mover el saldo). Requiere holdings:write e Idempotency-Key.
        Basta con dos de títulos, precio e invertido; el tercero se deriva."""
        return receipt_status(response, integration.create_holding(
            token, account_id, idempotency_key, body.model_dump(exclude_unset=True)), 201)

    @api.patch("/accounts/{account_id}/holdings/{holding_id}", operation_id="updateHolding",
               response_model=HoldingReceipt, responses={200: {"headers": ETAG_HEADER}})
    def update_holding(account_id: str, holding_id: int, body: HoldingPatch, token: Secret, response: Response,
                       if_match: str | None = Header(default=None)):
        """Edición de la compra o, si se envía precio de cierre, de la venta. Requiere holdings:write e If-Match.
        No admite venta parcial: cierra el lote entero."""
        result = integration.update_holding(token, account_id, holding_id, if_match,
                                            body.model_dump(exclude_unset=True))
        return receipt(response, result)

    @api.post("/accounts/{account_id}/holdings/{holding_id}/close", operation_id="closeHolding",
              response_model=HoldingCloseReceipt, responses={200: {"headers": ETAG_HEADER}})
    def close_holding(account_id: str, holding_id: int, body: HoldingClose, token: Secret, response: Response,
                      if_match: str | None = Header(default=None)):
        """Venta total de un lote: precio de cierre y comisión de venta explícitos. Requiere holdings:write e If-Match."""
        result = integration.close_holding(token, account_id, holding_id, if_match, body.model_dump(exclude_unset=True))
        return receipt(response, result)

    @api.post("/accounts/{account_id}/portfolio/close", operation_id="closePortfolio",
              response_model=ClosePortfolioResult)
    def close_portfolio(account_id: str, body: PortfolioClose, token: Secret,
                        idempotency_key: str = Header(min_length=1, max_length=200)):
        """Cierra todos los lotes abiertos de una cartera, con precio de cierre y comisión por lote.
        Requiere holdings:write e Idempotency-Key. No es lo mismo que cerrar un ticker."""
        return integration.close_portfolio(token, account_id, idempotency_key, body.model_dump(exclude_unset=True))

    @api.post("/accounts/{account_id}/portfolio/close-position", operation_id="closePosition",
              response_model=ClosePositionResult)
    def close_position(account_id: str, body: PositionClose, token: Secret,
                       idempotency_key: str = Header(min_length=1, max_length=200)):
        """Cierra todos los lotes abiertos de un ticker de una cartera (comisión única repartida por
        importe bruto). Requiere holdings:write e Idempotency-Key. No es lo mismo que cerrar la cartera."""
        return integration.close_position(token, account_id, idempotency_key, body.model_dump(exclude_unset=True))

    @api.post("/accounts/{account_id}/portfolio/rename", operation_id="renamePortfolio",
              response_model=PortfolioRenameResult)
    def rename_portfolio(account_id: str, body: PortfolioRename, token: Secret,
                         idempotency_key: str = Header(min_length=1, max_length=200)):
        """Renombra una cartera y sus conceptos persistidos. Requiere holdings:write e Idempotency-Key."""
        return integration.rename_portfolio(token, account_id, idempotency_key, body.model_dump(exclude_unset=True))

    # -- KPIs, consolidado e informe mensual -----------------------------------

    @api.get("/accounts/{account_id}/kpis", operation_id="getAccountKpis",
             response_model=AccountKpiResponse)
    def kpis(account_id: str, token: Secret, kpi_type: str = "mes", custom_range: str | None = None,
             currency: Currency | None = None, reference: datetime | None = None):
        """KPIs de la cuenta según su tipo (CASH o inversión). Requiere kpis:read. kpi_type: mes, trimestre, año o custom."""
        return integration.kpis(token, account_id, kpi_type, custom_range, currency, reference)

    @api.get("/consolidated/kpis", operation_id="getConsolidatedKpis",
             response_model=ConsolidatedKpisResponse)
    def consolidated_kpis(token: Secret, currency: Currency, kpi_type: str = "mes",
                          custom_range: str | None = None, reference: datetime | None = None,
                          fx_rates: str | None = Query(default=None, description="JSON de divisa origen a tasa explícita a la divisa destino, p. ej. {\"USD\": 1.08}.")):
        """Consolida solo las cuentas con consolidated:read. Requiere fx_rates explícito para cada divisa
        distinta de la destino; no se consulta ningún mercado."""
        return integration.consolidated_kpis(token, currency, kpi_type, custom_range, reference,
                                             _parse_fx_rates(fx_rates))

    @api.get("/accounts/{account_id}/monthly/{month}", operation_id="getMonthlyReport",
             response_model=MonthlyReportResponse)
    def monthly(account_id: str, month: str, token: Secret, currency: Currency | None = None):
        """Datos del informe mensual de gastos (CASH), sin rutas de ficheros. Requiere monthly:read.
        Oculta conceptos y subconceptos de patas enlazadas, enlaces y tipos de cambio."""
        return integration.monthly(token, account_id, month, currency)

    return api
