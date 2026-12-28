import { forwardRef, useImperativeHandle, useState } from 'react';
import { AccountMark } from '../../components/AccountMark';
import { Tooltip } from '../../components/Tooltip';
import { SectionHeading } from '../../components/SectionHeading';
import { fetchSaldoEvolucion, fetchMensualEvolucion, fetchGastosRanking } from '../../api/client';
import { DeleteAccountModal } from '../accounts/DeleteAccountModal';
import { KpiCards } from '../kpis/KpiCards';
import { PeriodSelector } from '../kpis/PeriodSelector';
import { useAccountKpis } from '../kpis/useAccountKpis';
import { MovimientosSection } from '../movimientos/MovimientosSection';
import { useAccountData } from '../movimientos/useAccountData';
import { ApuestasSection } from '../apuestas/ApuestasSection';
import { DEFAULT_RANGE_FILTER, type RangeFilter } from '../filters/RangeFilter';
import { RangeFilterBar } from '../filters/RangeFilterBar';
import { useRangeReport } from '../filters/useRangeReport';
import { SaldoChart } from '../charts/SaldoChart';
import { MensualChart } from '../charts/MensualChart';
import { GastosChart } from '../charts/GastosChart';
import { GastosEvolucionSection } from '../charts/GastosEvolucionSection';
import { RankingModeToggle } from '../charts/RankingModeToggle';
import { GastoAlert } from '../gastos/GastoAlert';
import { MonthlyExpenseExports } from '../gastos/MonthlyExpenseExports';
import { useGastosMesActual } from '../gastos/useGastosMesActual';
import { CashBudgetSection } from '../presupuestos/CashBudgetSection';
import { defaultVisiblePanels } from '../accounts/viewPanels';
import type { AccountViewHandle } from '../shared/viewHandle';
import type { AccountSummary, Currency, KpiPeriodFilter, RankingMode } from '../../api/types';

interface Props {
  account: AccountSummary;
  selectedCurrency?: Currency;
  onDataChanged: () => void;
}

export const CashAccountView = forwardRef<AccountViewHandle, Props>(function CashAccountView(
  { account, selectedCurrency, onDataChanged }, ref,
) {
  const reportCurrency = account.currency === 'MIXED' ? (selectedCurrency ?? 'EUR') : undefined;
  const currency = account.currency === 'MIXED' ? (selectedCurrency ?? 'EUR') : account.currency;
  const [period, setPeriod] = useState<KpiPeriodFilter>({ type: 'mes' });
  const [desgloseRange, setDesgloseRange] = useState<RangeFilter>(DEFAULT_RANGE_FILTER);
  const [gastosRange, setGastosRange] = useState<RangeFilter>(DEFAULT_RANGE_FILTER);
  const [apuestasRange, setApuestasRange] = useState<RangeFilter>(DEFAULT_RANGE_FILTER);
  const [gastosMode, setGastosMode] = useState<RankingMode>('media');
  const [gastosAggregation, setGastosAggregation] = useState<'mes' | 'año'>('mes');
  const [gastosYearRange, setGastosYearRange] = useState<RangeFilter>({ type: 'all' });
  const activeGastosRange = gastosAggregation === 'año' ? gastosYearRange : gastosRange;
  const [deleteModalOpen, setDeleteModalOpen] = useState(false);
  const [reportRevision, setReportRevision] = useState(0);
  const { kpi, reload: reloadKpis } = useAccountKpis(account.id, period, reportCurrency);
  const { data: accountData, reload: reloadData } = useAccountData(account.id);
  const data = reportCurrency ? accountData?.filter((row) => row.Moneda === reportCurrency) : accountData;
  const { report: saldoReport, reload: reloadSaldo } = useRangeReport(
    (f) => fetchSaldoEvolucion(account.id, f, reportCurrency),
    desgloseRange,
    [account.id, reportCurrency],
  );
  const { report: mensualReport, reload: reloadMensual } = useRangeReport(
    (f) => fetchMensualEvolucion(account.id, f, reportCurrency),
    desgloseRange,
    [account.id, reportCurrency],
  );
  const { report: gastosRanking, reload: reloadGastosRanking } = useRangeReport(
    (f) => fetchGastosRanking(account.id, f, f.type === 'all' || f.type === 'year' ? gastosMode : 'total', reportCurrency),
    activeGastosRange,
    [account.id, gastosMode, gastosAggregation, reportCurrency],
  );
  const { report: gastosMesActual, reload: reloadGastosMesActual } = useGastosMesActual(account.id, reportCurrency);
  const visiblePanels = new Set(account.visiblePanels ?? defaultVisiblePanels(account.kind));
  const hasBreakdownPanels = ['cash_balance', 'monthly'].some((panel) => visiblePanels.has(panel));

  function refreshAll() {
    reloadKpis();
    reloadData();
    reloadSaldo();
    reloadMensual();
    reloadGastosRanking();
    reloadGastosMesActual();
    setReportRevision((value) => value + 1);
    onDataChanged();
  }

  useImperativeHandle(ref, () => ({ refreshAll }));

  return (
    <>
      <div className="account-hero">
        <AccountMark name={account.name} kind={account.kind} theme={account.theme} />
        <div className="account-hero-copy">
          <div className="account-hero-title">
            <h2>{account.name}</h2>
            <span className="badge b-nomina">Cash</span>
          </div>
          <p>Día a día · gastos, nómina y apuestas</p>
        </div>
        <div className="account-hero-actions">
          <button className="btn btn-ghost btn-compact" onClick={() => setDeleteModalOpen(true)}>
            Eliminar cuenta
          </button>
          <PeriodSelector period={period} onChange={setPeriod} allowCustom />
        </div>
      </div>
      <DeleteAccountModal
        account={account}
        open={deleteModalOpen}
        onClose={() => setDeleteModalOpen(false)}
        onDeleted={onDataChanged}
      />
      {visiblePanels.has('overview') && (
        <>
          <SectionHeading title="Resumen general" />
          <div className="kpis">{kpi && <KpiCards kpi={kpi} period={period} currency={currency} />}</div>
          {gastosMesActual && <GastoAlert alert={gastosMesActual.alert} currency={currency} />}
        </>
      )}

      {visiblePanels.has('cash_budget') && (
        <>
          <SectionHeading title="Presupuesto" />
          <CashBudgetSection account={account.id} currency={currency} reportCurrency={reportCurrency} reloadToken={reportRevision} />
        </>
      )}

      {(visiblePanels.has('cash_balance') || visiblePanels.has('monthly') || visiblePanels.has('expenses') || visiblePanels.has('expense_evolution')) && (
        <>
          <SectionHeading title="Desglose" />
          {data && hasBreakdownPanels && <div className="filter-row"><RangeFilterBar data={data} filter={desgloseRange} onChange={setDesgloseRange} /></div>}
          <div className="charts-grid">
            {visiblePanels.has('cash_balance') && (
              <div className="chart-card">
                <div className="chart-label">Evolución del saldo</div>
                <div className="chart-plot">
                  {saldoReport && <SaldoChart kind={account.kind} report={saldoReport} currency={currency} theme={account.theme} />}
                </div>
              </div>
            )}
            {visiblePanels.has('monthly') && (
              <div className="chart-card">
                <div className="chart-label">Evolución mensual</div>
                <div className="chart-plot">{mensualReport && <MensualChart report={mensualReport} currency={currency} />}</div>
              </div>
            )}
            {visiblePanels.has('expenses') && gastosRanking && (
              <div className="chart-card full">
                <div className="chart-head">
                  <div className="chart-label chart-label--with-help">
                    Gastos por concepto
                    <Tooltip
                      label="Cómo se calculan los gastos por concepto"
                      content="Gasto neto por concepto: Gasto menos Devolución, en la fecha de cada movimiento. Las salidas a cuentas no registradas cuentan como gasto bruto y las transferencias entre tus cuentas no cuentan. Las barras usan escala de raíz cuadrada: un importe cuatro veces mayor dibuja el doble de longitud, no cuatro veces más."
                    />
                  </div>
                  <div className="chart-head-controls">
                    {data && <RangeFilterBar
                      data={data}
                      filter={activeGastosRange}
                      onChange={gastosAggregation === 'año' ? setGastosYearRange : setGastosRange}
                      allLabel="Histórico"
                      oneMonthLabel="Este mes"
                      historicalAndRecentMonthsOnly
                      aggregation={gastosAggregation}
                    />}
                    {gastosAggregation === 'mes' && gastosRange.type !== 'all'
                      ? <span className="gastos-current-total-label">Total del mes</span>
                      : <>
                        <div className="filter-bar" role="group" aria-label="Agregado mensual o anual">
                          <button
                            className={`fbtn ${gastosAggregation === 'mes' ? 'active' : ''}`}
                            onClick={() => setGastosAggregation('mes')}
                          >
                            Mes
                          </button>
                          <button
                            className={`fbtn ${gastosAggregation === 'año' ? 'active' : ''}`}
                            onClick={() => setGastosAggregation('año')}
                          >
                            Año
                          </button>
                        </div>
                        <RankingModeToggle
                          mode={gastosMode}
                          onChange={setGastosMode}
                          btnClass="gastos-mode-btn"
                          mediaLabel={gastosAggregation === 'año' ? 'Media/año' : 'Media/mes'}
                        />
                      </>}
                  </div>
                </div>
                <GastosChart
                  ranking={gastosRanking.ranking}
                  movements={data ?? []}
                  showDailyDetails={activeGastosRange.type === 'all'}
                  showMonthComparison={gastosAggregation === 'mes' && gastosRange.type !== 'all'}
                  comparisonMonth={gastosRange.fromYm}
                  aggregation={gastosAggregation}
                />
              </div>
            )}
            {visiblePanels.has('expenses') && <MonthlyExpenseExports account={account.id} />}
            {visiblePanels.has('expense_evolution') && (
              <GastosEvolucionSection
                account={account.id}
                currency={currency}
                theme={account.theme}
                movements={data ?? []}
                reportCurrency={reportCurrency}
                reloadToken={reportRevision}
              />
            )}
          </div>
        </>
      )}

      {visiblePanels.has('bets') && (
        <>
          <SectionHeading title="Apuestas" />
          {data && <div className="filter-row"><RangeFilterBar data={data} filter={apuestasRange} onChange={setApuestasRange} /></div>}
          <ApuestasSection account={account.id} currency={currency} reportCurrency={reportCurrency} filter={apuestasRange} reloadToken={reportRevision} onDataChanged={refreshAll} />
        </>
      )}

      <SectionHeading title="Movimientos" />
      {data && (
        <MovimientosSection
          account={account.id}
          kind={account.kind}
          currency={currency}
          data={data}
          allData={reportCurrency ? accountData ?? undefined : undefined}
          reportCurrency={reportCurrency}
          visiblePanels={account.visiblePanels ?? defaultVisiblePanels(account.kind)}
          onDataChanged={refreshAll}
        />
      )}
    </>
  );
});
