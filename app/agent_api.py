from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import Depends, FastAPI, Header, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from application.agent_errors import AgentAPIError
from application.use_cases.agent_integration import AgentIntegration
from domain.exceptions import DomainError
from infrastructure.persistence.sqlite.agent_tokens import AgentTokenRepository

Permission = Literal["movements:read", "movements:create", "movements:update", "balances:read", "expenses:read"]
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


def create_agent_api(repository):
    api = FastAPI(
        title="Borja Accounts — API de agentes", version="1.0.0", docs_url="/docs", redoc_url=None,
        description=("API de integración con grants explícitos por cuenta. Authorization: Bearer. "
                     "Fechas locales sin zona. Las lecturas no modifican datos. Los movimientos no incluyen saldo "
                     "y las transferencias ocultan concepto y subconcepto de la contraparte. "
                     "Las escrituras devuelven únicamente UUID y versión. No hay borrados ni transferencias. "
                     "Cada escritura del ledger puede invalidar los ETag de toda la cuenta."),
        responses={code: {"model": ErrorResponse, "description": description} for code, description in {
            400: "Regla de negocio incumplida", 401: "Token inválido, revocado o caducado",
            403: "Operación o cuenta no concedida", 404: "Recurso no encontrado en la cuenta",
            409: "Movimiento protegido o clave idempotente reutilizada con otro cuerpo",
            412: "Versión obsoleta; vuelve a leer y reaplica el cambio", 422: "Petición inválida",
            428: "Falta If-Match con el ETag del movimiento",
        }.items()},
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

    @api.middleware("http")
    async def no_store(request, call_next):
        response = await call_next(request)
        response.headers["Cache-Control"] = "no-store"
        return response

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
    def balance(account_id: str, token: Secret, currency: Currency | None = None):
        return integration.balance(token, account_id, currency)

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

    return api
