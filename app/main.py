"""
Capa HTTP de la app: FastAPI enruta, traduce DomainError al contrato JSON
{"error": ...} + status_code, y sirve frontend/dist/.

La lógica financiera vive en application/use_cases/ + domain/services/.
El store activo es SQLite (SQLiteMovementRepository). Los CSV no se leen
ni escriben desde aquí -- import/export vía scripts/migrate_csv_to_sqlite.py.
"""
import os
import sys
from datetime import datetime, timezone
from typing import Literal

# Garantiza que domain/application/infrastructure (paquetes hermanos de
# app/, en la raíz del repo) sean importables sin importar cómo se cargue
# este módulo (uvicorn, importlib directo desde el harness, etc.).
_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _REPO_ROOT not in sys.path:
    sys.path.insert(0, _REPO_ROOT)

from fastapi import FastAPI, Request
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, StrictBool

from application.use_cases.add_movement import AddMovementUseCase
from application.use_cases.ask_assistant import AskAssistantUseCase
from application.ports.query_executor import QueryExecutionError
from application.use_cases.create_account import CreateAccountUseCase
from application.use_cases.create_portfolio_holding import CreatePortfolioHoldingUseCase
from application.use_cases.close_portfolio import ClosePortfolioUseCase
from application.use_cases.get_fx_rate import GetFxRateUseCase
from application.use_cases.delete_account import DeleteAccountUseCase
from application.use_cases.delete_movement import DeleteMovementUseCase
from application.use_cases.edit_movement import EditMovementUseCase
from application.use_cases.get_account_kpis import GetAccountKPIsUseCase
from application.use_cases.get_consolidated_kpis import GetConsolidatedKPIsUseCase
from application.use_cases.get_betting_report import GetBettingReportUseCase
from application.use_cases.cash_budgets import (
    DeleteCashBudgetUseCase,
    GetCashBudgetStatusUseCase,
    GetCashBudgetsUseCase,
    UpsertCashBudgetUseCase,
)
from application.use_cases.get_investment_kpis import GetInvestmentKPIsUseCase
from application.use_cases.get_mensual_evolucion import GetMensualEvolucionUseCase
from application.use_cases.get_portfolio_report import GetPortfolioReportUseCase
from application.use_cases.get_saldo_evolucion import GetSaldoEvolucionUseCase
from application.use_cases.get_carteras_ranking import GetCarterasRankingUseCase
from application.use_cases.get_gastos_mes_actual import GetGastosMesActualUseCase
from application.use_cases.get_gastos_ranking import GetGastosRankingUseCase
from application.use_cases.get_gastos_evolucion import GetGastosEvolucionUseCase
from application.use_cases.manage_expense_recurrence import ManageExpenseRecurrenceUseCase
from application.use_cases.get_transfers_report import GetTransfersReportUseCase
from application.use_cases.edit_portfolio_holding import EditPortfolioHoldingUseCase
from application.use_cases.list_closed_portfolio_holdings import ListClosedPortfolioHoldingsUseCase
from application.use_cases.refresh_holding_prices import RefreshHoldingPricesUseCase
from application.use_cases.rename_portfolio import RenamePortfolioUseCase
from application.use_cases.transfer_between_accounts import TransferBetweenAccountsUseCase
from application.use_cases.update_account_theme import UpdateAccountThemeUseCase
from application.use_cases.update_account_view import UpdateAccountViewUseCase
from application.use_cases.update_portfolio_holding import UpdatePortfolioHoldingUseCase
from domain.exceptions import AssistantQueryError, DomainError, SavedAssistantQueryNotFoundError
from domain.services.ledger import LedgerService
from domain.services.portfolio_holdings import build_investment_ledger
from domain.value_objects import AccountKind
from infrastructure.market_data.yfinance_provider import YFinanceProvider
from infrastructure.ai.vertex_gemini import VertexGeminiModel
from infrastructure.ai.assistant_runtime import AssistantRuntime
from infrastructure.persistence.sqlite.repository import SQLiteMovementRepository
from infrastructure.persistence.sqlite.query_executor import SQLiteQueryExecutor

BASE_DIR = _REPO_ROOT

# Sin default oculto dentro de SQLiteMovementRepository (exige db_path
# explícito) -- pero esta capa de configuración sí resuelve uno real, para
# que `run.sh`/producción funcionen sin variables de entorno adicionales.
# El harness pasa siempre su propia ruta temporal vía BORJA_ACCOUNTS_DB.
DB_PATH = os.environ.get("BORJA_ACCOUNTS_DB", os.path.join(BASE_DIR, "accounts.db"))

app = FastAPI()

repository = SQLiteMovementRepository(DB_PATH)
assistant_runtime = AssistantRuntime(DB_PATH)
ledger = LedgerService()
market_data = YFinanceProvider()


def _known_account_ids() -> set[str]:
    """Nombres de cuenta existentes, resuelto en cada request -- con N/M
    cuentas dadas de alta dinámicamente (POST /api/accounts) esto ya no es
    un conjunto fijo calculado una sola vez al arrancar."""
    return {a.id for a in repository.list_accounts()}


def _combined_ledger(account, movements):
    """Histórico + Saldo de una cuenta -- para INVESTMENT con holdings,
    fusiona movements con una fila 'Inversión' por cartera de holdings
    (ver build_investment_ledger); el resto de cuentas usan movements tal
    cual."""
    if account.kind == AccountKind.INVESTMENT:
        holdings = repository.list_portfolio_holdings(account.id)
        if holdings:
            return build_investment_ledger(account.id, movements, holdings, ledger)
    return movements


# SPA React: build de Vite en frontend/dist/, generado con `npm run build`
# (gitignored; CI y run.sh lo reconstruyen). El index.html vanilla ya no
# está en el repo.
FRONTEND_DIST = os.path.join(BASE_DIR, "frontend", "dist")
_FRONTEND_ASSETS = os.path.join(FRONTEND_DIST, "assets")
if os.path.isdir(_FRONTEND_ASSETS):
    app.mount("/assets", StaticFiles(directory=_FRONTEND_ASSETS), name="assets")
# Si falta el build (checkout sin `npm run build` en frontend/), no se
# monta nada aquí -- falla más adelante, con mensaje claro, en GET / o en
# la aserción de scenario.py, no con un RuntimeError al importar el módulo.


def _run(fn, *args, **kwargs):
    """Invoca un caso de uso y traduce sus excepciones al mismo contrato
    JSON que exponía app.py: {"error": ...} + status_code."""
    try:
        return fn(*args, **kwargs), None
    except DomainError as e:
        return None, JSONResponse({"error": str(e)}, status_code=e.status_code)


def _reference_now() -> datetime:
    """Instante "ahora" usado por los cálculos de período (KPIs, etc.).
    Inyectable vía BORJA_ACCOUNTS_REFERENCE_NOW (ISO 8601) para que el
    golden master sea reproducible sin importar cuándo se ejecute; en
    producción no se setea esa variable y se usa el reloj real."""
    override = os.environ.get("BORJA_ACCOUNTS_REFERENCE_NOW")
    if override:
        return datetime.fromisoformat(override)
    return datetime.now(timezone.utc)


def _assistant_use_case() -> AskAssistantUseCase:
    return AskAssistantUseCase(
        VertexGeminiModel(
            project=assistant_runtime.active_project,
            location=os.environ.get("GOOGLE_CLOUD_LOCATION", "global"),
            model=os.environ.get("BORJA_ACCOUNTS_LLM_MODEL", "gemini-3.8-flash"),
        ), SQLiteQueryExecutor(DB_PATH), repository
    )


async def _read_json(request: Request):
    try:
        data = await request.json()
    except Exception:
        data = None
    if not data:
        return None, JSONResponse({"error": "JSON inválido o Content-Type incorrecto"}, status_code=400)
    return data, None


@app.post("/api/assistant")
async def ask_assistant(request: Request):
    if not assistant_status()["enabled"]:
        return JSONResponse(
            {"error": "El asistente está desactivado. Actívalo para esta sesión desde Asistente IA."},
            status_code=503,
        )
    data, err = await _read_json(request)
    if err:
        return err
    if not isinstance(data, dict):
        return JSONResponse({"error": "El cuerpo debe ser un objeto JSON"}, status_code=400)
    try:
        return _assistant_use_case().execute(
            prompt=data.get("prompt"),
            mode=data.get("mode", "read"),
            scope=data.get("scope"),
        )
    except AssistantQueryError as exc:
        body = {"error": str(exc)}
        if exc.attempts is not None:
            body["attempts"] = exc.attempts
        if exc.sql is not None:
            body["sql"] = exc.sql
        return JSONResponse(body, status_code=exc.status_code)


@app.get("/api/assistant/status")
def assistant_status():
    return assistant_runtime.status()


class AssistantPreferencesRequest(BaseModel):
    startupMode: Literal["enabled", "disabled", "ask"]
    project: str


class AssistantSessionRequest(BaseModel):
    enabled: StrictBool


@app.put("/api/assistant/preferences")
def save_assistant_preferences(data: AssistantPreferencesRequest):
    return assistant_runtime.save_preferences(data.startupMode, data.project)


@app.put("/api/assistant/session")
def set_assistant_session(data: AssistantSessionRequest):
    return assistant_runtime.set_session(data.enabled)


@app.post("/api/assistant/saved")
async def save_assistant_query(request: Request):
    data, err = await _read_json(request)
    if err:
        return err
    if not isinstance(data, dict):
        return JSONResponse({"error": "El cuerpo debe ser un objeto JSON"}, status_code=400)
    title = data.get("title")
    prompt = data.get("prompt")
    sql = data.get("sql")
    scope = data.get("scope")
    if not isinstance(title, str) or not title.strip() or len(title.strip()) > 120:
        return JSONResponse({"error": "El título debe tener entre 1 y 120 caracteres"}, status_code=422)
    if not isinstance(prompt, str) or not prompt.strip():
        return JSONResponse({"error": "La pregunta original está vacía"}, status_code=422)
    if not isinstance(scope, dict):
        return JSONResponse({"error": "El scope debe ser un objeto JSON"}, status_code=422)
    account_ids = scope.get("accountIds")
    if (
        not isinstance(account_ids, list)
        or not account_ids
        or not all(isinstance(item, str) for item in account_ids)
    ):
        return JSONResponse({"error": "El scope debe incluir accountIds como una lista de cuentas"}, status_code=422)
    if any(key in scope and not isinstance(scope[key], str) for key in ("from", "to")):
        return JSONResponse({"error": "Las fechas del scope deben ser texto"}, status_code=422)
    try:
        executor = SQLiteQueryExecutor(DB_PATH)
        executor.validate_scope(scope)
        executor.validate(sql, "read", scope)
    except QueryExecutionError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)
    saved_query = repository.save_assistant_query(title.strip(), prompt.strip(), sql, scope)
    return JSONResponse({"ok": True, "query": saved_query}, status_code=201)


@app.post("/api/assistant/pending/{query_id}/save")
def save_pending_assistant_query(query_id: str):
    try:
        saved_query = repository.save_pending_assistant_query(query_id)
    except ValueError as exc:
        return JSONResponse({"error": str(exc)}, status_code=422)
    if saved_query is None:
        return JSONResponse({"error": "La consulta temporal no existe o ha caducado"}, status_code=404)
    return JSONResponse({"ok": True, "query": saved_query}, status_code=201)


@app.post("/api/assistant/pending/{query_id}/execute")
def execute_pending_assistant_query(query_id: str):
    try:
        use_case = AskAssistantUseCase(None, SQLiteQueryExecutor(DB_PATH), repository)
        return use_case.confirm_write(query_id)
    except AssistantQueryError as exc:
        return JSONResponse({"error": str(exc)}, status_code=exc.status_code)


@app.get("/api/assistant/saved")
def list_saved_assistant_queries():
    return {"queries": repository.list_saved_assistant_queries()}


@app.post("/api/assistant/saved/{query_id}/execute")
def execute_saved_assistant_query(query_id: str):
    saved_query = repository.get_saved_assistant_query(query_id)
    if saved_query is None:
        return JSONResponse({"error": "Consulta guardada no encontrada"}, status_code=404)
    try:
        result = SQLiteQueryExecutor(DB_PATH).execute(saved_query["sql"], "read", saved_query["scope"])
    except QueryExecutionError as exc:
        return JSONResponse({"error": str(exc), "sql": saved_query["sql"]}, status_code=422)
    return {"ok": True, "sql": saved_query["sql"], "result": result.as_dict()}


@app.delete("/api/assistant/saved/{query_id}")
def delete_saved_assistant_query(query_id: str):
    try:
        repository.delete_saved_assistant_query(query_id)
    except SavedAssistantQueryNotFoundError as exc:
        return JSONResponse({"error": str(exc)}, status_code=404)
    return {"ok": True}


@app.put("/api/assistant/saved/{query_id}")
async def rename_saved_assistant_query(query_id: str, request: Request):
    data, err = await _read_json(request)
    if err:
        return err
    if not isinstance(data, dict):
        return JSONResponse({"error": "El cuerpo debe ser un objeto JSON"}, status_code=400)
    title = data.get("title")
    if not isinstance(title, str) or not title.strip() or len(title.strip()) > 120:
        return JSONResponse({"error": "El título debe tener entre 1 y 120 caracteres"}, status_code=422)
    try:
        query = repository.rename_saved_assistant_query(query_id, title.strip())
    except SavedAssistantQueryNotFoundError as exc:
        return JSONResponse({"error": str(exc)}, status_code=404)
    return {"ok": True, "query": query}


@app.get("/")
def index():
    return FileResponse(os.path.join(FRONTEND_DIST, "index.html"))


@app.get("/api/patrimonio")
def get_patrimonio():
    result = {}
    for cuenta in _known_account_ids():
        try:
            account = repository.get_account(cuenta)
            combined = _combined_ledger(account, repository.load(cuenta))
            result[cuenta] = round(float(combined[-1].balance), 2) if combined else 0.0
        except Exception:
            result[cuenta] = 0.0
    return result


@app.get("/api/accounts")
def get_accounts():
    result = []
    for account in repository.list_accounts():
        combined = _combined_ledger(account, repository.load(account.id))
        saldo = round(float(combined[-1].balance), 2) if combined else 0.0
        result.append({
            "id": account.id, "name": account.name, "kind": account.kind.value,
            "currency": account.currency, "saldo": saldo, "theme": account.theme,
            "visiblePanels": account.visible_panels,
        })
    return result


@app.post("/api/accounts")
async def create_account(request: Request):
    data, err = await _read_json(request)
    if err:
        return err
    account, err = _run(CreateAccountUseCase(repository, ledger).execute, data)
    if err:
        return err
    return {
        "ok": True, "id": account.id, "name": account.name, "kind": account.kind.value,
        "currency": account.currency, "theme": account.theme,
        "visiblePanels": account.visible_panels,
    }


@app.put("/api/accounts/{cuenta}")
async def update_account_theme(cuenta: str, request: Request):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    data, err = await _read_json(request)
    if err:
        return err
    account, err = _run(UpdateAccountThemeUseCase(repository).execute, cuenta, data)
    if err:
        return err
    return {"ok": True, "id": account.id, "theme": account.theme}


@app.put("/api/accounts/{cuenta}/view")
async def update_account_view(cuenta: str, request: Request):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    data, err = await _read_json(request)
    if err:
        return err
    account, err = _run(UpdateAccountViewUseCase(repository).execute, cuenta, data)
    if err:
        return err
    return {"ok": True, "id": account.id, "visiblePanels": account.visible_panels}


@app.delete("/api/accounts/{cuenta}")
def delete_account(cuenta: str):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    _, err = _run(DeleteAccountUseCase(repository).execute, cuenta)
    if err:
        return err
    return {"ok": True}


@app.get("/api/data/{cuenta}")
def get_data(cuenta: str):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    movements, err = _run(repository.load, cuenta)
    if err:
        return err
    account = repository.get_account(cuenta)
    combined = _combined_ledger(account, movements)
    idx_by_id = {m.id: i for i, m in enumerate(movements)}
    return [
        {
            "Fecha": m.occurred_at.strftime("%Y-%m-%d %H:%M:%S") if hasattr(m.occurred_at, "strftime") else str(m.occurred_at),
            "Tipo": m.type,
            "Concepto": m.concept,
            "Subconcepto": m.subconcept,
            "Total": m.amount,
            "Saldo": m.balance,
            "_idx": idx_by_id.get(m.id),
        }
        for m in combined
    ]


@app.get("/api/kpis/consolidated")
def get_consolidated_kpis(period: str = "mes", range: str | None = None, currency: str = "EUR"):
    result, err = _run(GetConsolidatedKPIsUseCase(repository, market_data).execute, currency, period, _reference_now(), range)
    if err:
        return err
    average = result.historical_average
    return {
        "currency": result.currency,
        "ingresos": result.ingresos, "ingresosCash": result.ingresos_cash, "ingresosPnl": result.ingresos_pnl,
        "ingresosDelta": {"diff": result.ingresos_delta},
        "gastos": result.gastos, "gastosDelta": {"diff": result.gastos_delta},
        "balance": result.balance, "balanceDelta": {"diff": result.balance_delta},
        "historicalAverage": {
            "periods": average.periods, "fromYm": average.from_ym, "toYm": average.to_ym,
            "ingresos": average.ingresos, "gastos": average.gastos, "balance": average.balance,
            "ingresosDelta": {"diff": average.ingresos_delta},
            "gastosDelta": {"diff": average.gastos_delta}, "balanceDelta": {"diff": average.balance_delta},
        } if average else None,
    }


@app.get("/api/accounts/{cuenta}/kpis")
def get_account_kpis(cuenta: str, period: str = "mes", year: str | None = None):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    kpi, err = _run(GetAccountKPIsUseCase(repository).execute, cuenta, period, _reference_now(), year)
    if err:
        return err
    return {
        "saldo": kpi.saldo,
        "ingresos": kpi.ingresos, "ingresosDelta": {"diff": kpi.ingresos_delta.diff},
        "gastos": kpi.gastos, "gastosDelta": {"diff": kpi.gastos_delta.diff},
        "balance": kpi.balance, "balanceDelta": {"diff": kpi.balance_delta.diff},
    }


@app.get("/api/accounts/{cuenta}/investment-kpis")
def get_investment_kpis(cuenta: str, period: str = "mes"):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    kpi, err = _run(GetInvestmentKPIsUseCase(repository, ledger).execute, cuenta, period, _reference_now())
    if err:
        return err
    return {
        "saldo": kpi.saldo, "saldoPreventa": kpi.saldo_preventa, "caja": kpi.caja,
        "aportado": kpi.aportado, "aportadoDelta": {"diff": kpi.aportado_delta.diff},
        "enCarteras": kpi.en_carteras, "enCarterasCount": kpi.en_carteras_count,
        "pnl": kpi.pnl, "pnlDelta": {"diff": kpi.pnl_delta.diff},
    }


@app.get("/api/accounts/{cuenta}/saldo-evolucion")
def get_saldo_evolucion(cuenta: str, range: str = "all", year: str | None = None):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    report, err = _run(GetSaldoEvolucionUseCase(repository, ledger).execute, cuenta, range, year, _reference_now())
    if err:
        return err
    return report


@app.get("/api/accounts/{cuenta}/mensual-evolucion")
def get_mensual_evolucion(cuenta: str, range: str = "all", year: str | None = None):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    report, err = _run(GetMensualEvolucionUseCase(repository).execute, cuenta, range, year, _reference_now())
    if err:
        return err
    return report


@app.get("/api/accounts/{cuenta}/carteras-ranking")
def get_carteras_ranking(cuenta: str, range: str = "all", year: str | None = None, mode: str = "media"):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    report, err = _run(
        GetCarterasRankingUseCase(repository).execute, cuenta, range, year, _reference_now(), mode,
    )
    if err:
        return err
    return report


@app.get("/api/accounts/{cuenta}/gastos-mes-actual")
def get_gastos_mes_actual(cuenta: str):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    report, err = _run(GetGastosMesActualUseCase(repository).execute, cuenta, _reference_now())
    if err:
        return err
    return report


@app.get("/api/accounts/{cuenta}/budget")
def get_cash_budgets(cuenta: str):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    result, err = _run(GetCashBudgetsUseCase(repository).execute, cuenta)
    if err:
        return err
    return result


@app.put("/api/accounts/{cuenta}/budget")
async def upsert_cash_budget(cuenta: str, request: Request):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    data, err = await _read_json(request)
    if err:
        return err
    result, err = _run(UpsertCashBudgetUseCase(repository).execute, cuenta, data)
    if err:
        return err
    return {"ok": True, "budget": result}


@app.delete("/api/accounts/{cuenta}/budget/{budget_id}")
def delete_cash_budget(cuenta: str, budget_id: int):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    _, err = _run(DeleteCashBudgetUseCase(repository).execute, cuenta, budget_id)
    if err:
        return err
    return {"ok": True}


@app.get("/api/accounts/{cuenta}/budget-status")
def get_cash_budget_status(
    cuenta: str,
    period: str = "month",
    year: int | None = None,
    month: int | None = None,
):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    result, err = _run(
        GetCashBudgetStatusUseCase(repository).execute,
        cuenta, period, year, month, _reference_now(),
    )
    if err:
        return err
    return result


@app.get("/api/accounts/{cuenta}/gastos-evolucion")
def get_gastos_evolucion(cuenta: str, range: str = "all", year: str | None = None):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    report, err = _run(
        GetGastosEvolucionUseCase(repository).execute, cuenta, range, year, _reference_now(),
    )
    if err:
        return err
    return report


@app.get("/api/accounts/{cuenta}/gastos-ranking")
def get_gastos_ranking(cuenta: str, range: str = "all", year: str | None = None, mode: str = "media"):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    report, err = _run(
        GetGastosRankingUseCase(repository).execute, cuenta, range, year, _reference_now(), mode,
    )
    if err:
        return err
    return report


@app.get("/api/accounts/{cuenta}/gastos/recurrentes")
def get_gastos_recurrentes(cuenta: str):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    return {"conceptos": ManageExpenseRecurrenceUseCase(repository).list(cuenta)}


@app.put("/api/accounts/{cuenta}/gastos/recurrentes")
async def update_gasto_recurrente(cuenta: str, request: Request):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    data, err = await _read_json(request)
    if err:
        return err
    if not isinstance(data, dict):
        return JSONResponse({"error": "El cuerpo debe ser un objeto JSON"}, status_code=400)
    result, err = _run(ManageExpenseRecurrenceUseCase(repository).update, cuenta, data)
    if err:
        return err
    return result


@app.get("/api/accounts/{cuenta}/transferencias")
def get_transferencias(cuenta: str, range: str = "all", year: str | None = None):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    report, err = _run(GetTransfersReportUseCase(repository).execute, cuenta, range, year, _reference_now())
    if err:
        return err
    return report


@app.get("/api/accounts/{cuenta}/carteras")
def get_carteras(cuenta: str, range: str = "all", year: str | None = None):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    report, err = _run(GetPortfolioReportUseCase(repository).execute, cuenta, range, year, _reference_now())
    if err:
        return err
    return report


@app.post("/api/accounts/{cuenta}/portfolio-holdings")
async def create_portfolio_holding(cuenta: str, request: Request):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    data, err = await _read_json(request)
    if err:
        return err
    result, err = _run(CreatePortfolioHoldingUseCase(repository, ledger).execute, cuenta, data)
    if err:
        return err
    return result


@app.post("/api/accounts/{cuenta}/portfolio-holdings/close-portfolio")
async def close_portfolio(cuenta: str, request: Request):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    data, err = await _read_json(request)
    if err:
        return err
    result, err = _run(ClosePortfolioUseCase(repository, ledger).execute, cuenta, data)
    if err:
        return err
    return result


@app.post("/api/accounts/{cuenta}/portfolio-holdings/close-position")
async def close_portfolio_position(cuenta: str, request: Request):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    data, err = await _read_json(request)
    if err:
        return err
    result, err = _run(ClosePortfolioUseCase(repository, ledger).execute_position, cuenta, data)
    if err:
        return err
    return result


@app.put("/api/accounts/{cuenta}/portfolio-holdings/{holding_id}")
async def update_portfolio_holding(cuenta: str, holding_id: int, request: Request):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    data, err = await _read_json(request)
    if err:
        return err
    result, err = _run(UpdatePortfolioHoldingUseCase(repository, ledger).execute, cuenta, holding_id, data)
    if err:
        return err
    return result


@app.get("/api/accounts/{cuenta}/portfolio-holdings/closed")
def list_closed_portfolio_holdings(cuenta: str):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    return ListClosedPortfolioHoldingsUseCase(repository).execute(cuenta)


@app.patch("/api/accounts/{cuenta}/portfolio-holdings/{holding_id}")
async def edit_portfolio_holding(cuenta: str, holding_id: int, request: Request):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    data, err = await _read_json(request)
    if err:
        return err
    result, err = _run(EditPortfolioHoldingUseCase(repository, ledger).execute, cuenta, holding_id, data)
    if err:
        return err
    return result


@app.post("/api/accounts/{cuenta}/portfolio-holdings/rename-portfolio")
async def rename_portfolio(cuenta: str, request: Request):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    data, err = await _read_json(request)
    if err:
        return err
    result, err = _run(RenamePortfolioUseCase(repository, ledger).execute, cuenta, data)
    if err:
        return err
    return result


@app.post("/api/accounts/{cuenta}/portfolio-holdings/refresh-prices")
def refresh_holding_prices(cuenta: str):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    result, err = _run(RefreshHoldingPricesUseCase(repository, market_data).execute, cuenta)
    if err:
        return err
    return {"ok": True, **result}


@app.get("/api/accounts/{cuenta}/apuestas")
def get_apuestas(cuenta: str, range: str = "all", year: str | None = None):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    report, err = _run(GetBettingReportUseCase(repository).execute, cuenta, range, year, _reference_now())
    if err:
        return err
    return report


@app.post("/api/movimiento/{cuenta}")
async def add_movimiento(cuenta: str, request: Request):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    data, err = await _read_json(request)
    if err:
        return err
    result, err = _run(AddMovementUseCase(repository, ledger).execute, cuenta, data)
    if err:
        return err
    return {"ok": True, **result}


@app.put("/api/movimiento/{cuenta}")
async def edit_movimiento(cuenta: str, request: Request):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    data, err = await _read_json(request)
    if err:
        return err
    saldo, err = _run(EditMovementUseCase(repository, ledger).execute, cuenta, data)
    if err:
        return err
    return {"ok": True, "saldo": saldo}


@app.delete("/api/movimiento/{cuenta}")
def delete_movimiento(cuenta: str):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    result, err = _run(DeleteMovementUseCase(repository, ledger).execute, cuenta)
    if err:
        return err
    eliminado, saldo = result
    return {"ok": True, "eliminado": eliminado, "saldo": saldo}


@app.delete("/api/movimiento/{cuenta}/{idx}")
def delete_movimiento_por_indice(cuenta: str, idx: int):
    if cuenta not in _known_account_ids():
        return JSONResponse({"detail": "Not Found"}, status_code=404)
    result, err = _run(DeleteMovementUseCase(repository, ledger).execute, cuenta, idx)
    if err:
        return err
    eliminado, saldo = result
    return {"ok": True, "eliminado": eliminado, "saldo": saldo}


@app.get("/api/fx")
def get_fx_rate(base: str, quote: str):
    result, err = _run(GetFxRateUseCase(market_data).execute, base, quote)
    if err:
        return err
    return result


@app.post("/api/transferencia")
async def transferencia(request: Request):
    data, err = await _read_json(request)
    if err:
        return err
    result, err = _run(TransferBetweenAccountsUseCase(repository, ledger, _known_account_ids()).execute, data)
    if err:
        return err
    saldo_origen, saldo_destino = result
    return {"ok": True, "saldo_origen": saldo_origen, "saldo_destino": saldo_destino}
