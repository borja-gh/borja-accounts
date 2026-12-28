import type { Currency } from '../../api/types';
import { useEffect, useRef, useState } from 'react';
import type { Data, Layout } from 'plotly.js-dist-min';
import { fetchGastosEvolucion } from '../../api/client';
import type { GastosEvolucionReport, GastosEvolucionSeries, Movement } from '../../api/types';
import { PlotlyChart } from '../../components/PlotlyChart';
import { CURRENCY_SUFFIX } from '../../lib/format';
import { chartLineColor, type ThemeName } from '../../styles/themes';
import { DEFAULT_RANGE_FILTER, type RangeFilter } from '../filters/RangeFilter';
import { RangeFilterBar } from '../filters/RangeFilterBar';
import { baseLayout } from './baseLayout';

type EvolutionView = 'brutos' | 'devoluciones' | 'neto';

const VIEW_OPTIONS: { value: EvolutionView; label: string; copy: string }[] = [
  { value: 'brutos', label: 'Gastos brutos', copy: 'Gastos brutos mensuales: Gasto y salidas externas.' },
  { value: 'devoluciones', label: 'Devoluciones', copy: 'Devoluciones mensuales.' },
  { value: 'neto', label: 'Gasto neto', copy: 'Gasto neto mensual: gastos brutos − devoluciones.' },
];

interface Props {
  account: string;
  currency: string;
  reportCurrency?: Currency;
  theme?: ThemeName | null;
  movements: Movement[];
  reloadToken: number;
}

export function GastosEvolucionSection({ account, currency, reportCurrency, theme, movements, reloadToken }: Props) {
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
  const [view, setView] = useState<EvolutionView>('brutos');
  const viewButtons = useRef<Array<HTMLButtonElement | null>>([]);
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
  const values = node ? (view === 'brutos' ? node.gastosBrutos : view === 'devoluciones' ? node.devoluciones : node.gastos) : [];
  const label = selectedSubconcept
    ? `${selectedConcept?.concepto} · ${selectedSubconcept.subconcepto ?? 'Otros'}`
    : selectedConcept?.concepto ?? 'Total de gastos';
  const viewCopy = VIEW_OPTIONS.find((option) => option.value === view)?.copy ?? '';
  const symbol = CURRENCY_SUFFIX[currency] ?? currency;
  const base = baseLayout();
  const traces: Data[] = [{
    x: report?.meses,
    y: values,
    type: 'scatter',
    mode: 'lines+markers',
    name: label,
    line: { color: chartLineColor(theme, 'CASH'), width: 2.5 },
    marker: { size: 6 },
    hovertemplate: `%{x}: <b>%{y:,.2f}${symbol}</b><extra></extra>`,
  }];
  const layout: Partial<Layout> = {
    ...base,
    showlegend: false,
    xaxis: { ...base.xaxis, type: 'category', nticks: 5, tickangle: 0, automargin: true },
    yaxis: { ...base.yaxis, ticksuffix: symbol, rangemode: 'tozero' },
  };

  function onViewKeyDown(event: React.KeyboardEvent<HTMLButtonElement>) {
    const index = VIEW_OPTIONS.findIndex((option) => option.value === view);
    let next = index;
    if (event.key === 'ArrowRight' || event.key === 'ArrowDown') next = (index + 1) % VIEW_OPTIONS.length;
    else if (event.key === 'ArrowLeft' || event.key === 'ArrowUp') next = (index + VIEW_OPTIONS.length - 1) % VIEW_OPTIONS.length;
    else if (event.key === 'Home') next = 0;
    else if (event.key === 'End') next = VIEW_OPTIONS.length - 1;
    else return;
    event.preventDefault();
    setView(VIEW_OPTIONS[next].value);
    viewButtons.current[next]?.focus();
  }

  return (
    <section className="chart-card full" aria-label="Evolución del gasto mensual" aria-busy={loading}>
      <div className="chart-head">
        <div className="chart-label">Evolución del gasto mensual</div>
        <RangeFilterBar data={movements} filter={filter} onChange={setFilter} />
      </div>
      <div className="expense-evolution-controls">
        <div className="segmented-control" role="radiogroup" aria-label="Tipo de gasto">
          {VIEW_OPTIONS.map((option, index) => (
            <button
              key={option.value}
              ref={(element) => { viewButtons.current[index] = element; }}
              type="button"
              role="radio"
              aria-checked={view === option.value}
              tabIndex={view === option.value ? 0 : -1}
              className={view === option.value ? 'is-active' : ''}
              onClick={() => setView(option.value)}
              onKeyDown={onViewKeyDown}
            >
              {option.label}
            </button>
          ))}
        </div>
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
      <p className="expense-evolution-copy">{label} · {viewCopy}</p>
      {loading ? <p role="status">Cargando evolución…</p>
        : error ? <p role="alert">{error}</p>
          : !report?.conceptos.length || !report.meses.length ? <p>No hay gastos para mostrar.</p>
            : <div className="chart-plot"><PlotlyChart traces={traces} layout={layout} /></div>}
    </section>
  );
}
