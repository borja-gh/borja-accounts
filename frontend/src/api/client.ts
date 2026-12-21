import type {
  AccountKpis,
  AccountSummary,
  AddMovementRequest,
  BettingReport,
  CarterasRankingReport,
  CreateAccountRequest,
  CreateAccountResult,
  DeleteAccountResult,
  DeleteResult,
  EditMovementRequest,
  GastosMesActualReport,
  GastosRankingReport,
  GastosEvolucionReport,
  InvestmentKpis,
  KpiPeriod,
  KpiPeriodFilter,
  MensualEvolucionReport,
  Movement,
  MutationResult,
  PortfolioReport,
  RankingMode,
  SaldoEvolucionReport,
  TransferRequest,
  TransferResult,
  UpdateAccountThemeResult,
  UpdateAccountViewResult,
  RefreshHoldingPricesResult,
  UpdatePortfolioHoldingRequest,
  UpdatePortfolioHoldingResult,
  ClosedPortfolioHolding,
  ConsolidatedKpis,
  EditPortfolioHoldingRequest,
  EditPortfolioHoldingResult,
  RenamePortfolioRequest,
  RenamePortfolioResult,
  CreateHoldingRequest,
  CreateHoldingResult,
  ClosePortfolioRequest,
  ClosePortfolioResult,
  ClosePortfolioPositionRequest,
  ClosePortfolioPositionResult,
  FxRateResult,
  BudgetPeriodType,
  CashBudgetsReport,
  CashBudgetStatus,
  SaveCashBudgetRequest,
  SaveCashBudgetResult,
  DeleteCashBudgetResult,
  ExpenseExportStatus,
} from './types';
import type { RangeFilter } from '../features/filters/RangeFilter';
import type { ThemeName } from '../styles/themes';

async function fetchRangeReport<T>(path: string, filter: RangeFilter, extraParams?: Record<string, string>): Promise<T> {
  const params = new URLSearchParams({ range: filter.type, ...extraParams });
  if (filter.type === 'custom' && filter.fromYm && filter.toYm) {
    params.set('year', `${filter.fromYm}:${filter.toYm}`);
  } else if (filter.year !== undefined) {
    params.set('year', String(filter.year));
  }
  const res = await fetch(`${path}?${params}`);
  return res.json();
}

export async function fetchAccounts(): Promise<AccountSummary[]> {
  const res = await fetch('/api/accounts');
  if (!res.ok) throw new Error(`GET /api/accounts failed: ${res.status}`);
  return res.json();
}

export async function createAccount(body: CreateAccountRequest): Promise<CreateAccountResult> {
  const res = await fetch('/api/accounts', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const json = await res.json();
  return { ok: res.ok, ...json };
}

export async function updateAccountTheme(cuenta: string, theme: ThemeName): Promise<UpdateAccountThemeResult> {
  const res = await fetch(`/api/accounts/${cuenta}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ theme }),
  });
  const json = await res.json();
  return { ok: res.ok, ...json };
}

export async function updateAccountView(cuenta: string, visiblePanels: string[]): Promise<UpdateAccountViewResult> {
  const res = await fetch(`/api/accounts/${cuenta}/view`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ visiblePanels }),
  });
  const json = await res.json();
  return { ok: res.ok, ...json };
}

export async function deleteAccount(cuenta: string): Promise<DeleteAccountResult> {
  const res = await fetch(`/api/accounts/${cuenta}`, { method: 'DELETE' });
  const json = await res.json();
  return { ok: res.ok, ...json };
}

export async function fetchConsolidatedKpis(period: KpiPeriodFilter, currency: string): Promise<ConsolidatedKpis | null> {
  const params = new URLSearchParams({ period: period.type, currency });
  if (period.type === 'custom' && period.fromYm && period.toYm) {
    params.set('range', `${period.fromYm}:${period.toYm}`);
  }
  const res = await fetch(`/api/kpis/consolidated?${params}`);
  if (!res.ok) return null;
  return res.json();
}

export async function fetchAccountKpis(cuenta: string, period: KpiPeriodFilter): Promise<AccountKpis | null> {
  const params = new URLSearchParams({ period: period.type });
  if (period.type === 'custom' && period.fromYm && period.toYm) {
    params.set('year', `${period.fromYm}:${period.toYm}`);
  }
  const res = await fetch(`/api/accounts/${cuenta}/kpis?${params}`);
  // Un 400 (rango inválido) devuelve {"error": ...}, no un AccountKpis --
  // tratarlo como tal rompía KpiDelta (delta.diff de un campo inexistente).
  if (!res.ok) return null;
  return res.json();
}

export async function fetchInvestmentKpis(cuenta: string, period: KpiPeriod): Promise<InvestmentKpis> {
  const res = await fetch(`/api/accounts/${cuenta}/investment-kpis?period=${encodeURIComponent(period)}`);
  return res.json();
}

export async function fetchAccountData(cuenta: string): Promise<Movement[]> {
  const res = await fetch(`/api/data/${cuenta}?include_identity=true`);
  return res.json();
}

async function expenseExports(cuenta: string, request?: RequestInit): Promise<ExpenseExportStatus> {
  const res = await fetch(`/api/accounts/${encodeURIComponent(cuenta)}/expense-exports`, request);
  if (!res.ok) {
    const body = await res.json().catch(() => null);
    throw new Error(body?.error || 'No se pudo acceder a las exportaciones');
  }
  return res.json();
}

export function fetchExpenseExports(cuenta: string, signal?: AbortSignal): Promise<ExpenseExportStatus> {
  return expenseExports(cuenta, { signal });
}

export function saveExpenseExportFolder(cuenta: string, folder: string): Promise<ExpenseExportStatus> {
  return expenseExports(cuenta, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ folder }),
  });
}

export function exportExpenseMonth(cuenta: string, month: string): Promise<ExpenseExportStatus> {
  return expenseExports(cuenta, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ month }),
  });
}

export async function addMovement(cuenta: string, body: AddMovementRequest): Promise<MutationResult> {
  const res = await fetch(`/api/movimiento/${cuenta}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const json = await res.json();
  return { ok: res.ok, ...json };
}

export async function editMovement(cuenta: string, body: EditMovementRequest, etag?: string | null): Promise<MutationResult> {
  const res = await fetch(`/api/movimiento/${cuenta}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json', ...(etag ? { 'If-Match': etag } : {}) },
    body: JSON.stringify(body),
  });
  const json = await res.json();
  return { ok: res.ok, ...json };
}

export async function deleteLastMovement(cuenta: string): Promise<DeleteResult> {
  const res = await fetch(`/api/movimiento/${cuenta}`, { method: 'DELETE' });
  const json = await res.json();
  return { ok: res.ok, ...json };
}

export async function deleteMovement(cuenta: string, idx: number, etag?: string | null): Promise<DeleteResult> {
  const res = await fetch(`/api/movimiento/${cuenta}/${idx}`, {
    method: 'DELETE',
    headers: etag ? { 'If-Match': etag } : {},
  });
  const json = await res.json();
  return { ok: res.ok, ...json };
}

export function fetchApuestas(cuenta: string, filter: RangeFilter): Promise<BettingReport> {
  return fetchRangeReport(`/api/accounts/${cuenta}/apuestas`, filter);
}

export function fetchCarteras(cuenta: string, filter: RangeFilter): Promise<PortfolioReport> {
  return fetchRangeReport(`/api/accounts/${cuenta}/carteras`, filter);
}

export async function updatePortfolioHolding(
  cuenta: string,
  holdingId: number,
  body: UpdatePortfolioHoldingRequest,
): Promise<UpdatePortfolioHoldingResult> {
  const res = await fetch(`/api/accounts/${cuenta}/portfolio-holdings/${holdingId}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const json = await res.json();
  return { ok: res.ok, ...json };
}

export async function editPortfolioHolding(
  cuenta: string,
  holdingId: number,
  body: EditPortfolioHoldingRequest,
): Promise<EditPortfolioHoldingResult> {
  const res = await fetch(`/api/accounts/${cuenta}/portfolio-holdings/${holdingId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const json = await res.json();
  return { ok: res.ok, ...json };
}

export async function fetchClosedPortfolioHoldings(cuenta: string): Promise<ClosedPortfolioHolding[]> {
  const res = await fetch(`/api/accounts/${cuenta}/portfolio-holdings/closed`);
  if (!res.ok) throw new Error(`GET portfolio-holdings/closed failed: ${res.status}`);
  return res.json();
}

export async function renamePortfolio(
  cuenta: string,
  body: RenamePortfolioRequest,
): Promise<RenamePortfolioResult> {
  const res = await fetch(`/api/accounts/${cuenta}/portfolio-holdings/rename-portfolio`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const json = await res.json();
  return { ok: res.ok, ...json };
}

export async function closePortfolio(
  cuenta: string,
  body: ClosePortfolioRequest,
): Promise<ClosePortfolioResult> {
  const res = await fetch(`/api/accounts/${cuenta}/portfolio-holdings/close-portfolio`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const json = await res.json();
  return { ok: res.ok, ...json };
}

export async function closePortfolioPosition(
  cuenta: string,
  body: ClosePortfolioPositionRequest,
): Promise<ClosePortfolioPositionResult> {
  const res = await fetch(`/api/accounts/${cuenta}/portfolio-holdings/close-position`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const json = await res.json();
  return { ok: res.ok, ...json };
}

export async function refreshHoldingPrices(cuenta: string): Promise<RefreshHoldingPricesResult> {
  const res = await fetch(`/api/accounts/${cuenta}/portfolio-holdings/refresh-prices`, { method: 'POST' });
  const json = await res.json();
  return { ok: res.ok, ...json };
}

export async function createPortfolioHolding(
  cuenta: string,
  body: CreateHoldingRequest,
): Promise<CreateHoldingResult> {
  const res = await fetch(`/api/accounts/${cuenta}/portfolio-holdings`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const json = await res.json();
  return { ok: res.ok, ...json };
}

export async function fetchFxRate(base: string, quote: string): Promise<FxRateResult> {
  const params = new URLSearchParams({ base, quote });
  const res = await fetch(`/api/fx?${params}`);
  const json = await res.json();
  return { ok: res.ok, ...json };
}

export async function submitTransfer(body: TransferRequest): Promise<TransferResult> {
  const res = await fetch('/api/transferencia', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const json = await res.json();
  return { ok: res.ok, ...json };
}

export function fetchSaldoEvolucion(cuenta: string, filter: RangeFilter): Promise<SaldoEvolucionReport> {
  return fetchRangeReport(`/api/accounts/${cuenta}/saldo-evolucion`, filter);
}

export function fetchMensualEvolucion(cuenta: string, filter: RangeFilter): Promise<MensualEvolucionReport> {
  return fetchRangeReport(`/api/accounts/${cuenta}/mensual-evolucion`, filter);
}

export function fetchGastosRanking(cuenta: string, filter: RangeFilter, mode: RankingMode): Promise<GastosRankingReport> {
  return fetchRangeReport(`/api/accounts/${cuenta}/gastos-ranking`, filter, { mode });
}

export async function fetchGastosEvolucion(cuenta: string, filter: RangeFilter): Promise<GastosEvolucionReport> {
  const report = await fetchRangeReport<GastosEvolucionReport & { error?: string; detail?: string }>(
    `/api/accounts/${cuenta}/gastos-evolucion`, filter,
  );
  if (report.error || report.detail) throw new Error(report.error || report.detail);
  return report;
}

export function fetchCarterasRanking(cuenta: string, filter: RangeFilter, mode: RankingMode): Promise<CarterasRankingReport> {
  return fetchRangeReport(`/api/accounts/${cuenta}/carteras-ranking`, filter, { mode });
}

export async function fetchGastosMesActual(cuenta: string): Promise<GastosMesActualReport> {
  const res = await fetch(`/api/accounts/${cuenta}/gastos-mes-actual`);
  return res.json();
}

export async function fetchCashBudgets(cuenta: string): Promise<CashBudgetsReport> {
  const res = await fetch(`/api/accounts/${cuenta}/budget`);
  return res.json();
}

export async function fetchCashBudgetStatus(
  cuenta: string,
  periodType: BudgetPeriodType,
  year: number,
  month: number,
): Promise<CashBudgetStatus> {
  const selectedMonth = periodType === 'year' ? 0 : month;
  const params = new URLSearchParams({ period: periodType, year: String(year), month: String(selectedMonth) });
  const res = await fetch(`/api/accounts/${cuenta}/budget-status?${params}`);
  return res.json();
}

export async function saveCashBudget(cuenta: string, body: SaveCashBudgetRequest): Promise<SaveCashBudgetResult> {
  const res = await fetch(`/api/accounts/${cuenta}/budget`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  });
  const json = await res.json();
  return { ok: res.ok, ...json };
}

export async function deleteCashBudget(cuenta: string, budgetId: number): Promise<DeleteCashBudgetResult> {
  const res = await fetch(`/api/accounts/${cuenta}/budget/${budgetId}`, { method: 'DELETE' });
  const json = await res.json();
  return { ok: res.ok, ...json };
}
