import type { ThemeName } from '../styles/themes';

export type AccountId = string;
export type AccountKind = 'CASH' | 'INVESTMENT';
export type Currency = 'EUR' | 'USD';
export type KpiPeriod = 'mes' | 'trimestre' | 'año';
export type KpiPeriodType = KpiPeriod | 'custom';

export interface ConsolidatedKpis {
  currency: 'EUR' | 'USD';
  ingresos: number;
  ingresosCash: number;
  ingresosPnl: number;
  gastos: number;
  balance: number;
  ingresosDelta: Delta;
  gastosDelta: Delta;
  balanceDelta: Delta;
  historicalAverage: {
    periods: number;
    fromYm: string;
    toYm: string;
    ingresos: number;
    gastos: number;
    balance: number;
    ingresosDelta: Delta;
    gastosDelta: Delta;
    balanceDelta: Delta;
  } | null;
}

export interface KpiPeriodFilter {
  type: KpiPeriodType;
  /** Solo con type: 'custom' -- 'YYYY-MM', ambos inclusive. */
  fromYm?: string;
  toYm?: string;
}

export interface AccountSummary {
  id: AccountId;
  name: string;
  kind: AccountKind;
  currency: Currency;
  saldo: number;
  theme?: ThemeName | null;
  visiblePanels?: string[] | null;
}

export interface CreateAccountRequest {
  name: string;
  kind: AccountKind;
  currency: Currency;
  initialBalance?: number;
  theme?: ThemeName;
}

export interface CreateAccountResult {
  ok: boolean;
  id: string;
  name: string;
  kind: AccountKind;
  currency: Currency;
  theme?: ThemeName | null;
  error?: string;
}

export interface UpdateAccountThemeResult {
  ok: boolean;
  id: string;
  theme?: ThemeName | null;
  error?: string;
}

export interface UpdateAccountViewResult {
  ok: boolean;
  id?: string;
  visiblePanels?: string[];
  error?: string;
}

export interface DeleteAccountResult {
  ok: boolean;
  error?: string;
}

export interface Delta {
  diff: number;
}

export interface AccountKpis {
  saldo: number;
  ingresos: number;
  ingresosDelta: Delta;
  gastos: number;
  gastosDelta: Delta;
  balance: number;
  balanceDelta: Delta;
}

export interface InvestmentKpis {
  saldo: number;
  saldoPreventa: number;
  caja: number;
  aportado: number;
  aportadoDelta: Delta;
  enCarteras: number;
  enCarterasCount: number;
  pnl: number;
  pnlDelta: Delta;
}

export interface Movement {
  Fecha: string;
  Tipo: string;
  Concepto: string;
  Subconcepto: string | null;
  Total: number;
  Saldo: number;
  _idx: number | null;
}

export interface AddMovementRequest {
  fecha: string;
  tipo: string;
  concepto: string;
  total: number;
  subconcepto?: string | null;
  recurrente?: boolean;
}

export interface EditMovementRequest {
  idx: number;
  tipo: string;
  concepto: string;
  total: number;
  fecha: string;
  subconcepto?: string | null;
}

export interface MutationResult {
  ok: boolean;
  saldo: number;
  conceptoNuevo?: boolean;
  error?: string;
}

export interface DeleteResult {
  ok: boolean;
  eliminado: Movement;
  saldo: number;
  error?: string;
}

export interface OpenBetPosition {
  concepto: string;
  subconcepto?: string | null;
  fi: string;
  banca: number;
}

export interface ClosedBetPosition {
  Concepto: string;
  Subconcepto?: string | null;
  fi: string;
  fr: string;
  banca: number;
  devuelto: number;
  bal: number;
  crec: number;
  balH: number;
  crecH: number;
}

export interface BettingReport {
  openCount: number;
  closedCount: number;
  openPositions: OpenBetPosition[];
  closedPositions: ClosedBetPosition[];
  openTotal: number;
  totalApostado: number;
  totalBets: number;
  totalPnL: number;
  totalPnLPct: number;
  winRate: number;
  wins: number;
}

export interface PortfolioHoldingDetail {
  id: number;
  ticker: string;
  company: string;
  shares: number;
  avgPrice: number;
  capital: number;
  closePrice: number | null;
  currentPrice: number | null;
  pnl: number | null;
  pnlPct: number | null;
  note: string | null;
}

export interface OpenInvestPosition {
  concepto: string;
  fi: string;
  invertido: number;
  pnl: number | null;
  pnlPct: number | null;
  holdings: PortfolioHoldingDetail[];
}

export interface ClosedInvestPosition {
  Concepto: string;
  fi: string;
  fr: string;
  invertido: number;
  devuelto: number;
  bal: number;
  roi: number;
  balH: number;
  roiH: number;
}

export interface PortfolioReport {
  openCount: number;
  closedCount: number;
  openPositions: OpenInvestPosition[];
  closedPositions: ClosedInvestPosition[];
  openTotal: number;
  totalInv: number;
  totalCarteras: number;
  totalPnL: number;
  totalRoi: number;
}

export interface TransferRequest {
  origen: AccountId;
  destino: AccountId;
  total: number;
  fecha: string;
  exchangeRate?: number;
  subconcepto?: string | null;
}

export interface TransferResult {
  ok: boolean;
  saldo_origen: number;
  saldo_destino: number;
  error?: string;
}

export interface UpdatePortfolioHoldingRequest {
  closePrice?: number | null;
  currentPrice?: number | null;
  note?: string | null;
  fecha?: string;
}

export interface CreateHoldingRequest {
  portfolio: string;
  ticker: string;
  company?: string;
  shares: number;
  price: number;
  capital?: number;
  fee?: number;
  fecha?: string;
}

export interface CreateHoldingResult {
  ok: boolean;
  id?: number;
  portfolio?: string;
  ticker?: string;
  capital?: number;
  caja?: number;
  error?: string;
}

export interface FxRateResult {
  ok: boolean;
  base?: string;
  quote?: string;
  rate?: number;
  error?: string;
}

export interface UpdatePortfolioHoldingResult {
  ok: boolean;
  closePrice: number | null;
  currentPrice: number | null;
  note: string | null;
  error?: string;
}

export interface EditPortfolioHoldingRequest {
  ticker?: string;
  company?: string;
  shares?: number;
  price?: number;
  capital?: number;
  fee?: number;
  contributedAt?: string;
}

export interface EditPortfolioHoldingResult {
  ok: boolean;
  id?: number;
  error?: string;
}

export interface ClosedPortfolioHolding {
  id: number;
  portfolio: string;
  ticker: string;
  company: string;
  shares: number;
  avgPrice: number;
  capital: number;
  closePrice: number;
  proceeds: number;
  pnl: number;
  pnlPct: number | null;
  contributedAt: string;
}

export interface RenamePortfolioRequest {
  portfolio: string;
  newName: string;
}

export interface RenamePortfolioResult {
  ok: boolean;
  portfolio?: string;
  holdings?: number;
  error?: string;
}

export interface RefreshHoldingPricesResult {
  ok: boolean;
  updated: number;
  total: number;
  failedTickers: string[];
  conversions: Array<{ ticker: string; fromCurrency: string; toCurrency: string; rate: number }>;
  error?: string;
}

export interface ClosePortfolioRequest {
  portfolio: string;
  fecha: string;
  prices: Array<{ holdingId: number; closePrice: number }>;
}

export interface ClosePortfolioResult {
  ok: boolean;
  portfolio?: string;
  closed?: number;
  error?: string;
}

export interface ClosePortfolioPositionRequest {
  portfolio: string;
  ticker: string;
  closePrice: number;
  fecha: string;
}

export interface ClosePortfolioPositionResult {
  ok: boolean;
  portfolio?: string;
  ticker?: string;
  closed?: number;
  shares?: number;
  error?: string;
}

export interface SaldoEvolucionReport {
  dates: string[];
  saldos: number[];
  actual: number;
}

export interface MensualEvolucionReport {
  meses: string[];
  ingresos: number[];
  gastos: number[];
  balance: number[];
}

export interface GastosEvolucionReport {
  meses: string[];
  gastos: number[];
  conceptos: {
    concepto: string;
    gastos: number[];
    subconceptos: { subconcepto: string | null; gastos: number[] }[];
  }[];
}

export interface RankingEntry {
  concepto: string;
  valor: number;
}

export interface GastosRankingSection {
  entries: GastosRankingEntry[];
  hasGastos: boolean;
  hoverSuffix: string;
  meses: string[];
}

export interface GastosRankingEntry extends RankingEntry {
  recurrente: boolean;
  mesesConGasto: number;
  mesesEvaluados: number;
  desviacion: number;
  mensual: number[];
  desglose: Array<{ subconcepto: string | null; valor: number }>;
}

export interface ExpenseRecurrenceConcept {
  concepto: string;
  recurrente: boolean;
}

export interface ExpenseRecurrenceList {
  conceptos: ExpenseRecurrenceConcept[];
}

export interface ExpenseRecurrenceUpdateResult {
  ok: boolean;
  concepto?: string;
  recurrente?: boolean;
  error?: string;
}

export interface GastosRankingReport {
  ranking: GastosRankingSection;
}

export interface CarterasRankingReport {
  entries: RankingEntry[];
  hoverSuffix: string;
}

export interface GastoAlert {
  isWarning: boolean;
  curTotal: number;
  pct: number | null;
  monthsCount: number;
  avg: number;
}

export interface GastosMesActualReport {
  alert: GastoAlert | null;
}

export type BudgetPeriodType = 'month' | 'year';

export interface CashBudget {
  id: number;
  accountId: AccountId;
  periodType: BudgetPeriodType;
  year: number;
  month: number;
  amount: number;
}

export interface CashBudgetsReport {
  budgets: CashBudget[];
}

export interface CashBudgetStatus {
  periodType: BudgetPeriodType;
  year: number;
  month: number;
  budgetId: number | null;
  budget: number | null;
  spent: number;
  remaining: number | null;
  percentage: number | null;
  overBudget: boolean;
}

export interface SaveCashBudgetRequest {
  periodType: BudgetPeriodType;
  year: number;
  month: number;
  amount: number;
}

export interface SaveCashBudgetResult {
  ok: boolean;
  budget?: CashBudget;
  error?: string;
}

export interface DeleteCashBudgetResult {
  ok: boolean;
  error?: string;
}

export type AssistantMode = 'read' | 'write';

export interface AssistantStatus {
  enabled: boolean;
  activeProject: string | null;
  startupMode: 'enabled' | 'disabled' | 'ask';
  project: string;
  promptOnStart: boolean;
  error: string | null;
}

export interface AssistantScope {
  accountIds: string[];
  from?: string;
  to?: string;
}

export interface AssistantRequest {
  mode: AssistantMode;
  prompt: string;
  scope: AssistantScope;
}

export interface AssistantQueryStep {
  id: string;
  description: string;
  sql: string;
  mode: AssistantMode;
  status: 'executed' | 'failed' | 'confirmation_required';
  error?: string | null;
  rowCount?: number | null;
}

export interface SavedAssistantQuery {
  id: string;
  title: string;
  prompt: string;
  sql: string;
  scope: AssistantScope;
  createdAt: string;
}

export interface SaveAssistantQueryRequest {
  title: string;
  prompt: string;
  sql: string;
  scope: AssistantScope;
}

export interface PendingAssistantQueryResult {
  ok: boolean;
  query?: SavedAssistantQuery;
  error?: string;
}

export interface SaveAssistantQueryResult {
  ok: boolean;
  query?: SavedAssistantQuery;
  error?: string;
}

export interface SavedAssistantQueriesResult {
  queries: SavedAssistantQuery[];
}

export interface ExecuteSavedAssistantQueryResult {
  ok: boolean;
  sql?: string;
  result?: AssistantResult['result'];
  error?: string;
}

export interface ExecutePendingAssistantQueryResult {
  ok: boolean;
  query?: AssistantQueryStep;
  result?: AssistantResult['result'];
  error?: string;
}

export interface DeleteSavedAssistantQueryResult {
  ok: boolean;
  error?: string;
}

export interface AssistantResult {
  ok: boolean;
  title?: string;
  answer?: string;
  answerMarkdown?: string;
  sql?: string;
  toolCalls?: number;
  queries?: AssistantQueryStep[];
  query?: AssistantQueryStep;
  requiresConfirmation?: boolean;
  result?: {
    columns: string[];
    rows: Array<Record<string, string | number | null>>;
    rowCount: number;
    affectedRows?: number;
    lastInsertId?: number;
  };
  error?: string;
}

export type RankingMode = 'media' | 'total';
