import type { Currency } from '../../api/types';
import { useEffect, useState } from 'react';
import type { Data, Layout } from 'plotly.js-dist-min';
import { fetchGastosEvolucion } from '../../api/client';
import type { GastosEvolucionReport, GastosEvolucionSeries, Movement } from '../../api/types';
import { PlotlyChart } from '../../components/PlotlyChart';
import { CURRENCY_SUFFIX } from '../../lib/format';
import type { ThemeName } from '../../styles/themes';
import { DEFAULT_RANGE_FILTER, type RangeFilter } from '../filters/RangeFilter';
import { RangeFilterBar } from '../filters/RangeFilterBar';
import { baseLayout } from './baseLayout';

type EvolutionKey = 'brutos' | 'devoluciones' | 'neto';

const SERIES: {
  key: EvolutionKey;
  label: string;
  color: string;
  dashed: boolean;
  values: (node: GastosEvolucionSeries) => number[];
}[] = [
  { key: 'brutos', label: 'Gastos brutos', color: '#d92d20', dashed: false, values: (node) => node.gastosBrutos },
  { key: 'devoluciones', label: 'Devoluciones', color: '#1f77b4', dashed: false, values: (node) => node.devoluciones },
  { key: 'neto', label: 'Gasto neto', color: '#7c3aed', dashed: true, values: (node) => node.gastos },
];

interface Props {
  account: string;
  currency: string;
  reportCurrency?: Currency;
  theme?: ThemeName | null;
  movements: Movement[];
  reloadToken: number;
}

export function GastosEvolucionSection({ account, currency, reportCurrency, movements, reloadToken }: Props) {
  const [filter, setFilter] = useState<RangeFilter>(DEFAULT_RANGE_FILTER);
  const [response, setResponse] = useState<{
    report: GastosEvolucionReport | null;
    error: string;
    account: string;
    filter: RangeFilter;
    reloadToken: number;
  } | null>(null);
  const [concept, setConcept] = useState('');
  const [subconcept, setSubconcept] = useState('');
  const [visible, setVisible] = useState<Record<EvolutionKey, boolean>>({ brutos: true, devoluciones: true, neto: true });
  const loading = !response || response.account !== account || response.filter !== filter || response.reloadToken !== reloadToken;
  const report = response?.report;
  const error = loading ? '' : response.error;

  useEffect(() => {
    let active = true;
    fetchGastosEvolucion(account, filter, reportCurrency)
      .then((report) => {
        if (active) setResponse({ report, error: '', account, filter, reloadToken });
      })
      .catch(() => {
        if (active) setResponse({ report: null, error: 'No se pudo cargar la evolución del gasto.', account, filter, reloadToken });
      });
    return () => { active = false; };
  }, [account, filter, reloadToken, reportCurrency]);

  const selectedConcept = report?.conceptos.find((item) => item.concepto === concept);
  const selectedSubconcept = selectedConcept?.subconceptos.find((item) => JSON.stringify(item.subconcepto) === subconcept);
  const node: GastosEvolucionSeries | undefined = selectedSubconcept ?? selectedConcept ?? report ?? undefined;
  const symbol = CURRENCY_SUFFIX[currency] ?? currency;
  const base = baseLayout();
  const traces: Data[] = SERIES.filter((series) => visible[series.key] && node).map((series) => ({
    x: report?.meses,
    y: series.values(node!),
    type: 'scatter',
    mode: 'lines+markers',
    name: series.label,
    line: { color: series.color, width: 2.5, dash: series.dashed ? 'dash' : undefined },
    marker: { color: series.color, size: 6 },
    hovertemplate: `${series.label}: <b>%{y:,.2f}${symbol}</b><extra></extra>`,
  } as Data));
  const layout: Partial<Layout> = {
    ...base,
    showlegend: false,
    xaxis: { ...base.xaxis, type: 'category', nticks: 5, tickangle: 0, automargin: true },
    yaxis: { ...base.yaxis, ticksuffix: symbol, rangemode: 'tozero' },
  };

  function toggleSeries(key: EvolutionKey) {
    setVisible((current) => {
      if (current[key] && Object.values(current).filter(Boolean).length === 1) return current;
      return { ...current, [key]: !current[key] };
    });
  }

  return (
    <section className="chart-card full" aria-label="Evolución del gasto mensual" aria-busy={loading}>
      <div className="chart-head">
        <div className="chart-label">Evolución del gasto mensual</div>
        <RangeFilterBar data={movements} filter={filter} onChange={setFilter} />
      </div>
      <div className="expense-evolution-controls">
        <label>
          Concepto
          <select value={selectedConcept?.concepto ?? ''} disabled={loading || !!error} onChange={(event) => {
            setConcept(event.target.value);
            setSubconcept('');
          }}>
            <option value="">Total de gastos</option>
            {report?.conceptos.map((item) => <option key={item.concepto} value={item.concepto}>{item.concepto}</option>)}
          </select>
        </label>
        <label>
          Subconcepto
          <select value={selectedSubconcept ? JSON.stringify(selectedSubconcept.subconcepto) : ''}
            disabled={!selectedConcept || loading || !!error} onChange={(event) => setSubconcept(event.target.value)}>
            <option value="">Todos los subconceptos</option>
            {selectedConcept?.subconceptos.map((item) => (
              <option key={JSON.stringify(item.subconcepto)} value={JSON.stringify(item.subconcepto)}>
                {item.subconcepto ?? 'Otros (sin subconcepto)'}
              </option>
            ))}
          </select>
        </label>
      </div>
      <div className="expense-evolution-legend" role="group" aria-label="Series visibles">
        {SERIES.map((series) => (
          <button
            key={series.key}
            type="button"
            aria-pressed={visible[series.key]}
            className={`expense-evolution-legend-item${visible[series.key] ? '' : ' is-off'}`}
            onClick={() => toggleSeries(series.key)}
          >
            <span
              aria-hidden="true"
              className={`expense-evolution-legend-swatch${series.dashed ? ' is-dashed' : ''}`}
              style={{ borderTopColor: series.color }}
            />
            {series.label}
          </button>
        ))}
      </div>
      {loading ? <p role="status">Cargando evolución…</p>
        : error ? <p role="alert">{error}</p>
          : !report?.conceptos.length || !report.meses.length ? <p>No hay gastos para mostrar.</p>
            : <div className="chart-plot"><PlotlyChart traces={traces} layout={layout} /></div>}
    </section>
  );
}
