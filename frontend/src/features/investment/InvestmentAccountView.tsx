import { forwardRef, useImperativeHandle, useState } from 'react';
import { AccountMark } from '../../components/AccountMark';
import { SectionHeading } from '../../components/SectionHeading';
import { fetchCarteras, fetchSaldoEvolucion, refreshHoldingPrices } from '../../api/client';
import { useToast } from '../../components/ToastContext';
import { DeleteAccountModal } from '../accounts/DeleteAccountModal';
import { KpiCardsInvestment } from '../kpis/KpiCardsInvestment';
import { PeriodSelector } from '../kpis/PeriodSelector';
import { useInvestmentKpis } from '../kpis/useInvestmentKpis';
import { MovimientosSection } from '../movimientos/MovimientosSection';
import { useAccountData } from '../movimientos/useAccountData';
import { CreateHoldingModal } from '../inversiones/CreateHoldingModal';
import { InversionesSection } from '../inversiones/InversionesSection';
import { defaultVisiblePanels } from '../accounts/viewPanels';
import { DEFAULT_RANGE_FILTER, type RangeFilter } from '../filters/RangeFilter';
import { RangeFilterBar } from '../filters/RangeFilterBar';
import { useRangeReport } from '../filters/useRangeReport';
import { SaldoChart } from '../charts/SaldoChart';
import { CarterasChart } from '../charts/CarterasChart';
import type { AccountViewHandle } from '../shared/viewHandle';
import type { AccountSummary, Currency, KpiPeriod } from '../../api/types';

interface Props {
  account: AccountSummary;
  selectedCurrency?: Currency;
  onDataChanged: () => void;
}

export const InvestmentAccountView = forwardRef<AccountViewHandle, Props>(function InvestmentAccountView(
  { account, selectedCurrency, onDataChanged },
  ref,
) {
  const reportCurrency = account.currency === 'MIXED' ? (selectedCurrency ?? 'EUR') : undefined;
  const currency = account.currency === 'MIXED' ? (selectedCurrency ?? 'EUR') : account.currency;
  const [period, setPeriod] = useState<KpiPeriod>('mes');
  const [rangeFilter, setRangeFilter] = useState<RangeFilter>(DEFAULT_RANGE_FILTER);
  const [deleteModalOpen, setDeleteModalOpen] = useState(false);
  const [createHoldingOpen, setCreateHoldingOpen] = useState(false);
  const [refreshingPrices, setRefreshingPrices] = useState(false);
  const [priceBanner, setPriceBanner] = useState<{
    updated: number;
    total: number;
    failedTickers: string[];
    conversions: Array<{ ticker: string; fromCurrency: string; toCurrency: string; rate: number }>;
  } | null>(null);
  const showToast = useToast();
  const { kpi, reload: reloadKpis } = useInvestmentKpis(account.id, period, reportCurrency);
  const { data: accountData, reload: reloadData } = useAccountData(account.id);
  const data = reportCurrency ? accountData?.filter((row) => row.Moneda === reportCurrency) : accountData;
  const { report: saldoReport, reload: reloadSaldo } = useRangeReport(
    (f) => fetchSaldoEvolucion(account.id, f, reportCurrency),
    rangeFilter,
    [account.id, reportCurrency],
  );
  const { report: carterasDetail, reload: reloadCarterasDetail } = useRangeReport(
    (f) => fetchCarteras(account.id, f, reportCurrency),
    rangeFilter,
    [account.id, reportCurrency],
  );
  const visiblePanels = new Set(account.visiblePanels ?? defaultVisiblePanels(account.kind));
  const hasRangePanels = ['investment_balance', 'holdings'].some((panel) => visiblePanels.has(panel));

  function refreshAll() {
    reloadKpis();
    reloadData();
    reloadSaldo();
    reloadCarterasDetail();
    onDataChanged();
  }

  useImperativeHandle(ref, () => ({ refreshAll }));

  async function handleRefreshPrices() {
    setRefreshingPrices(true);
    setPriceBanner(null);
    try {
      const result = await refreshHoldingPrices(account.id, reportCurrency);
      if (!result.ok) {
        showToast(result.error || 'Error al consultar precios', 'err');
        return;
      }
      setPriceBanner({
        updated: result.updated,
        total: result.total,
        failedTickers: result.failedTickers,
        conversions: result.conversions ?? [],
      });
      reloadKpis();
      reloadCarterasDetail();
    } catch {
      showToast('Error de conexión', 'err');
    } finally {
      setRefreshingPrices(false);
    }
  }

  return (
    <>
      <div className="account-hero">
        <AccountMark name={account.name} kind={account.kind} theme={account.theme} />
        <div className="account-hero-copy">
          <div className="account-hero-title">
            <h2>{account.name}</h2>
            <span className="badge b-inversion">Inversión</span>
          </div>
          <p>Capital y carteras</p>
        </div>
        <div className="account-hero-actions">
          <button className="btn btn-ghost btn-compact" onClick={() => setDeleteModalOpen(true)}>
            Eliminar cuenta
          </button>
          <PeriodSelector period={{ type: period }} onChange={(p) => setPeriod(p.type as KpiPeriod)} />
        </div>
      </div>
      <DeleteAccountModal
        account={account}
        open={deleteModalOpen}
        onClose={() => setDeleteModalOpen(false)}
        onDeleted={onDataChanged}
      />

      <div className="price-toolbar">
        <button className="btn btn-ghost btn-compact" onClick={() => setCreateHoldingOpen(true)}>
          + Holding
        </button>
        <button className="btn btn-ghost btn-compact" disabled={refreshingPrices} onClick={handleRefreshPrices}>
          {refreshingPrices ? 'Consultando…' : 'Precios actuales'}
        </button>
        {priceBanner && (
          <span className={`soft-alert compact ${priceBanner.failedTickers.length ? 'warn' : 'ok'}`}>
            {`${priceBanner.updated}/${priceBanner.total} posiciones actualizadas`}
            {priceBanner.conversions.map((conversion) =>
              ` · ${conversion.ticker} ${conversion.fromCurrency}→${conversion.toCurrency} ×${conversion.rate.toLocaleString('es-ES', { minimumFractionDigits: 6, maximumFractionDigits: 6 })}`,
            )}
            {priceBanner.failedTickers.length > 0 && ` · fallo en ${priceBanner.failedTickers.join(', ')}`}
          </span>
        )}
      </div>
      <CreateHoldingModal
        open={createHoldingOpen}
        account={account.id}
        currency={currency}
        reportCurrency={reportCurrency}
        caja={kpi?.caja ?? 0}
        portfolios={carterasDetail?.openPositions.map((p) => p.concepto) ?? []}
        onClose={() => setCreateHoldingOpen(false)}
        onCreated={refreshAll}
      />

      {visiblePanels.has('overview') && (
        <>
          <SectionHeading title="Resumen general" />
          <div className="kpis kpis-6">{kpi && <KpiCardsInvestment kpi={kpi} period={period} currency={currency} />}</div>
        </>
      )}

      {data && hasRangePanels && (
        <div className="filter-row">
          <RangeFilterBar data={data} filter={rangeFilter} onChange={setRangeFilter} />
        </div>
      )}

      {(visiblePanels.has('investment_balance') || visiblePanels.has('portfolios')) && (
        <>
          <SectionHeading title="Desglose" />
          <div className={`charts-grid ${visiblePanels.has('investment_balance') && visiblePanels.has('portfolios') ? '' : 'single-chart'}`}>
            {visiblePanels.has('investment_balance') && (
              <div className="chart-card">
                <div className="chart-label">
                  {`${reportCurrency ? 'Evolución del saldo' : 'Capital aportado · histórico'} (${currency})`}
                </div>
                <div className="chart-plot">
                  {saldoReport && <SaldoChart
                    kind={account.kind}
                    report={saldoReport}
                    currency={currency}
                    label={reportCurrency ? 'Saldo' : undefined}
                    theme={account.theme}
                  />}
                </div>
              </div>
            )}
            {visiblePanels.has('portfolios') && (
              <div className="chart-card">
                <div className="chart-head">
                  <div>
                    <div className="chart-label">Capital por cartera</div>
                    <p className="portfolio-distribution-copy">Carteras abiertas · capital a coste</p>
                  </div>
                </div>
                {carterasDetail && <CarterasChart report={carterasDetail} currency={currency} kind={account.kind} theme={account.theme} />}
              </div>
            )}
          </div>
        </>
      )}

      {visiblePanels.has('holdings') && (
        <>
          <SectionHeading title="Inversiones" />
          <InversionesSection
            account={account.id}
            currency={currency}
            reportCurrency={reportCurrency}
            report={carterasDetail}
            onSaved={refreshAll}
          />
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
