import { useState } from 'react';
import type { Delta, KpiPeriodFilter } from '../api/types';
import { PeriodSelector } from '../features/kpis/PeriodSelector';
import { useConsolidatedKpis } from '../features/kpis/useConsolidatedKpis';
import { money } from '../lib/format';

type Currency = 'EUR' | 'USD';

function Comparison({ label, delta, currency, inverse, average, title }: {
  label: string;
  delta: Delta | null;
  currency: string;
  inverse?: boolean;
  average?: number;
  title?: string;
}) {
  const diff = delta?.diff;
  const color = diff === undefined || diff === 0 ? 'neu' : (inverse ? diff < 0 : diff > 0) ? 'pos' : 'neg';
  return (
    <div className="header-consolidated-comparison" title={title}>
      <span>{label}{average !== undefined && <small>{money(average, currency)}</small>}</span>
      <span className={`kpi-delta ${color}`}>
        {diff === undefined ? 'Sin histórico'
          : `${diff === 0 ? '=' : diff > 0 ? '↑' : '↓'} ${diff > 0 ? '+' : ''}${money(diff, currency)}`}
      </span>
    </div>
  );
}

function Metric({ label, value, delta, averageDelta, average, historyTitle, currency, inverse, className, title }: {
  label: string;
  value: number;
  delta: Delta;
  averageDelta: Delta | null;
  average?: number;
  historyTitle?: string;
  currency: string;
  inverse?: boolean;
  className?: string;
  title?: string;
}) {
  return (
    <div className="header-consolidated-metric" title={title}>
      <div className="header-consolidated-metric-head">
        <span className="header-consolidated-label">{label}</span>
        <span className={`header-consolidated-value ${className ?? ''}`}>{money(value, currency)}</span>
      </div>
      <div className="header-consolidated-comparisons">
        <Comparison label="Anterior" delta={delta} currency={currency} inverse={inverse} />
        <Comparison label="Media" delta={averageDelta} average={average} title={historyTitle} currency={currency} inverse={inverse} />
      </div>
    </div>
  );
}

export function HeaderConsolidatedKpis() {
  const [period, setPeriod] = useState<KpiPeriodFilter>({ type: 'mes' });
  const [currency, setCurrency] = useState<Currency>('EUR');
  const kpi = useConsolidatedKpis(period, currency);
  const average = kpi?.historicalAverage;
  const periodName = period.type === 'trimestre' ? 'trimestres' : period.type === 'año' ? 'años'
    : period.type === 'custom' ? 'bloques de igual duración' : 'meses';
  const historyTitle = average
    ? `Media de ${average.periods} ${periodName} (${average.fromYm} a ${average.toYm}). Incluye periodos vacíos y el primer periodo registrado sin prorrateo; excluye el periodo mostrado y los aún no terminados.`
    : 'No hay periodos históricos anteriores disponibles.';

  return (
    <div className="header-consolidated">
      <div className="settings-field">
        <span className="settings-field-label">Periodo</span>
        <PeriodSelector period={period} onChange={setPeriod} allowCustom />
      </div>
      <div className="settings-field">
        <span className="settings-field-label">Divisa</span>
        <div className="filter-bar settings-currency" role="group" aria-label="Divisa del consolidado">
          {(['EUR', 'USD'] as const).map((value) => (
            <button
              key={value}
              type="button"
              className={`fbtn ${currency === value ? 'active' : ''}`}
              aria-pressed={currency === value}
              onClick={() => setCurrency(value)}
            >
              {value}
            </button>
          ))}
        </div>
      </div>
      {kpi ? (
        <div className="header-consolidated-metrics">
          <Metric
            label="Ingresos"
            value={kpi.ingresos}
            delta={kpi.ingresosDelta}
            averageDelta={average?.ingresosDelta ?? null}
            average={average?.ingresos}
            historyTitle={historyTitle}
            currency={kpi.currency}
            className="pos"
            title={`Cash ${money(kpi.ingresosCash, kpi.currency)} · PnL inversión ${money(kpi.ingresosPnl, kpi.currency)}`}
          />
          <Metric label="Gastos" value={kpi.gastos} delta={kpi.gastosDelta}
            averageDelta={average?.gastosDelta ?? null} average={average?.gastos} historyTitle={historyTitle}
            currency={kpi.currency} inverse className="neg" />
          <Metric
            label="Balance"
            value={kpi.balance}
            delta={kpi.balanceDelta}
            averageDelta={average?.balanceDelta ?? null}
            average={average?.balance}
            historyTitle={historyTitle}
            currency={kpi.currency}
            className={kpi.balance >= 0 ? 'pos' : 'neg'}
          />
        </div>
      ) : (
        <span className="header-consolidated-empty">—</span>
      )}
    </div>
  );
}
