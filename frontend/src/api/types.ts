import type { ThemeName } from '../styles/themes';

export type AccountId = string;
export type AccountKind = 'CASH' | 'INVESTMENT';
export type Currency = 'EUR' | 'USD';
export type AccountCurrency = Currency | 'MIXED';
export type KpiPeriod = 'mes' | 'trimestre' | 'año';
export type KpiPeriodType = KpiPeriod | 'custom';

export interface ConsolidatedKpiBreakdownRow {
  accountId: string;
  name: string;
  kind: 'CASH' | 'INVESTMENT';
  currency: 'EUR' | 'USD';
  rate: number;
  ingresosCash: number;
  ingresosPnl: number;
  gastosBrutos: number;
  devoluciones: number;
  gastos: number;
  balance: number;
  balanceConvertido: number;
  conciliacion: {
    saldoInicial: number;
    transferenciasEntrantes: number;
    transferenciasSalientes: number;
    otros: number;
    saldoFinal: number;
  };
}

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
  gastosBrutos?: number;
  devoluciones?: number;
  gastosBrutosDelta?: Delta;
  devolucionesDelta?: Delta;
  ingresosCashDelta?: Delta;
  ingresosPnlDelta?: Delta;
  desglose?: ConsolidatedKpiBreakdownRow[];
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

interface AccountDetails {
  id: AccountId;
  name: string;
  kind: AccountKind;
  theme?: ThemeName | null;
  visiblePanels?: string[] | null;
}

export type AccountSummary = AccountDetails & (
  | { currency: Currency; saldo: number }
  | { currency: 'MIXED'; balances: Record<Currency, number> }
);

export interface CreateAccountRequest {
  name: string;
  kind: AccountKind;
  currency: AccountCurrency;
  initialBalance?: number;
  initialCurrency?: Currency;
  theme?: ThemeName;
}

export interface CreateAccountResult {
  ok: boolean;
  id: string;
  name: string;
  kind: AccountKind;
  currency: AccountCurrency;
  theme?: ThemeName | null;
  error?: string;
}

export interface UpdateAccountThemeResult {
  ok: boolean;
  currency?: AccountCurrency;
  id: string;
  theme?: ThemeName | null;
  error?: string;
}

export interface CurrencyOptionsByCurrency {
  movementCount: number;
  holdingCount: number;
  balance: number;
}

export interface CurrencyOptions {
  currency: 'EUR' | 'USD' | 'MIXED';
  revertTo: 'EUR' | 'USD' | null;
  blockedReason: string | null;
  byCurrency: Record<'EUR' | 'USD', CurrencyOptionsByCurrency>;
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
  gastosBrutos?: number;
  devoluciones?: number;
  gastosBrutosDelta?: Delta;
  devolucionesDelta?: Delta;
  entradas?: number;
  entradasDelta?: Delta;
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
  _etag?: string | null;
  _linkedTransfer?: boolean;
  Moneda?: Currency;
  transferLinked?: boolean;
  holdingManaged?: boolean;
}

export interface AddMovementRequest {
  currency?: Currency;
  fecha: string;
  tipo: string;
  concepto: string;
  total: number;
  subconcepto?: string | null;
}

export interface ExpenseExportStatus {
  folder: string | null;
  firstMonth: string | null;
  pending: string[];
  history: { month: string; version: number; path: string; csvPath: string | null; exportedAt: string }[];
}

export interface EditMovementRequest {
  currency?: Currency;
  idx: number;
  tipo?: string;
  concepto?: string;
  total?: number;
  fecha?: string;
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
  buyCommission: number;
  saleCommission: number;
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
  originCurrency?: Currency;
  destinationCurrency?: Currency;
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
  saleCommission?: number;
}

export interface CreateHoldingRequest {
  currency?: Currency;
  portfolio: string;
  ticker: string;
  company?: string;
  shares: number;
  price: number;
  capital?: number;
  fee?: number;
  buyCommission?: number;
  fecha?: string;
}

export interface CreateHoldingResult {
  ok: boolean;
  id?: number;
  portfolio?: string;
  ticker?: string;
  capital?: number;
  buyCommission?: number;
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
  saleCommission?: number;
  proceeds?: number;
  error?: string;
}

export interface EditPortfolioHoldingRequest {
  ticker?: string;
  company?: string;
  shares?: number;
  price?: number;
  capital?: number;
  fee?: number;
  buyCommission?: number;
  contributedAt?: string;
}

export interface EditPortfolioHoldingResult {
  ok: boolean;
  id?: number;
  capital?: number;
  buyCommission?: number;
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
  buyCommission: number;
  saleCommission: number;
  closePrice: number;
  proceeds: number;
  pnl: number;
  pnlPct: number | null;
  contributedAt: string;
  closedAt: string | null;
  currency?: Currency;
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
  currency?: Currency;
  portfolio: string;
  fecha: string;
  prices: Array<{ holdingId: number; closePrice: number; saleCommission?: number }>;
}

export interface ClosePortfolioResult {
  ok: boolean;
  portfolio?: string;
  closed?: number;
  error?: string;
}

export interface ClosePortfolioPositionRequest {
  currency?: Currency;
  portfolio: string;
  ticker: string;
  closePrice: number;
  fecha: string;
  saleCommission?: number;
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
  gastosBrutos: number[];
  devoluciones: number[];
  gastos: number[];
  balance: number[];
  mediaBalance: number | null;
}

export interface GastosEvolucionSeries {
  gastosBrutos: number[];
  devoluciones: number[];
  gastos: number[];
}

export interface GastosEvolucionConcepto extends GastosEvolucionSeries {
  concepto: string;
  subconceptos: Array<{ subconcepto: string | null } & GastosEvolucionSeries>;
}

export interface GastosEvolucionReport extends GastosEvolucionSeries {
  meses: string[];
  conceptos: GastosEvolucionConcepto[];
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
  mesesConGasto: number;
  mesesEvaluados: number;
  desviacion: number;
  mensual: number[];
  desglose: Array<{ subconcepto: string | null; valor: number }>;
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
  currency?: Currency;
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
  currency?: Currency;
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

export type RankingMode = 'media' | 'total';
