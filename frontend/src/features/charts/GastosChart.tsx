import { useState } from 'react';
import type { Data, Layout } from 'plotly.js-dist-min';
import type { GastosRankingEntry, GastosRankingSection, Movement } from '../../api/types';
import { PlotlyChart } from '../../components/PlotlyChart';
import { baseLayout } from './baseLayout';
import { expenseAmount, isExternalOutflow } from '../../domain/expenses';

function conceptColor(value: number, maxValue: number) {
  const intensity = Math.abs(value) / maxValue;
  return `hsl(170 ${35 + 35 * intensity}% ${85 - 52 * intensity}%)`;
}

function barGeometry(value: number, maxValue: number, signed: boolean) {
  const width = Math.sqrt(Math.abs(value) / maxValue) * (signed ? 50 : 100);
  return {
    width: `${width}%`,
    left: value < 0 ? undefined : signed ? '50%' : 0,
    right: value < 0 ? '50%' : undefined,
    minWidth: value === 0 ? 0 : undefined,
  };
}

const subconceptColors = ['#8250df', '#0969da', '#bf8700', '#d1246e', '#0e7490'];

function monthDistance(from: string, to: string) {
  return (Number(to.slice(0, 4)) - Number(from.slice(0, 4))) * 12
    + Number(to.slice(5, 7)) - Number(from.slice(5, 7)) + 1;
}

function previousMonth(value: string) {
  const date = new Date(Number(value.slice(0, 4)), Number(value.slice(5, 7)) - 2, 1);
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}`;
}

function comparison(movements: Movement[], concept: string, selectedMonth: string, subconcept?: string | null) {
  const conceptExpenses = movements.filter((movement) => (movement.Tipo === 'Gasto' || movement.Tipo === 'Devolución' || isExternalOutflow(movement)) && movement.Concepto === concept);
  const expenses = subconcept === undefined
    ? conceptExpenses
    : conceptExpenses.filter((movement) => movement.Subconcepto === subconcept);
  const lastMonth = previousMonth(selectedMonth);
  // La media histórica divide entre los meses de calendario desde el primer
  // movimiento de la cuenta, incluyendo meses sin movimientos: es la misma
  // ventana que usa el ranking del backend.
  const recordStart = movements.reduce<string | null>((first, movement) => {
    const month = movement.Fecha.slice(0, 7);
    return first === null || month < first ? month : first;
  }, null);
  const historicalMonths = recordStart && recordStart <= lastMonth ? monthDistance(recordStart, lastMonth) : 0;
  const historicalTotal = recordStart
    ? expenses.reduce((total, movement) => {
      const month = movement.Fecha.slice(0, 7);
      return month >= recordStart && month <= lastMonth ? total + expenseAmount(movement) : total;
    }, 0)
    : 0;
  const totalInMonth = (month: string) => expenses
    .filter((movement) => movement.Fecha.startsWith(month))
    .reduce((total, movement) => total + expenseAmount(movement), 0);
  return {
    thisMonth: totalInMonth(selectedMonth),
    lastMonth: totalInMonth(lastMonth),
    // Sin gasto anterior no hay media que mostrar: null deja la píldora en "—".
    historicalAverage: historicalMonths && historicalTotal > 0 ? historicalTotal / historicalMonths : null,
  };
}

function monthlySubconcepts(movements: Movement[], concept: string, selectedMonth: string) {
  const subconcepts = [...new Set(movements
    .filter((movement) => (movement.Tipo === 'Gasto' || movement.Tipo === 'Devolución' || isExternalOutflow(movement)) && movement.Concepto === concept)
    .map((movement) => movement.Subconcepto))];
  return subconcepts.map((subconcepto) => {
    const metrics = comparison(movements, concept, selectedMonth, subconcepto);
    return {
      subconcepto,
      valor: metrics.thisMonth,
      lastMonth: metrics.lastMonth,
      historicalAverage: metrics.historicalAverage,
    };
  }).filter((group) => group.valor !== 0).sort((a, b) => b.valor - a.valor || (a.subconcepto ?? '').localeCompare(b.subconcepto ?? '', 'es'));
}

function dailyExpenses(movements: Movement[], concept: string) {
  const totals = new Map<string, number>();
  for (const movement of movements) {
    if (!(['Gasto', 'Devolución'].includes(movement.Tipo) || isExternalOutflow(movement)) || movement.Concepto !== concept) continue;
    const day = movement.Fecha.slice(0, 10);
    totals.set(day, (totals.get(day) ?? 0) + expenseAmount(movement));
  }
  return [...totals.values()].map((amount) => Number(amount.toFixed(2)));
}

export function GastosChart({
  ranking,
  movements = [],
  showDailyDetails = true,
  showMonthComparison = false,
  comparisonMonth,
  aggregation = 'mes',
}: {
  ranking: GastosRankingSection;
  movements?: Movement[];
  showDailyDetails?: boolean;
  showMonthComparison?: boolean;
  comparisonMonth?: string;
  aggregation?: 'mes' | 'año';
}) {
  const [openConcepts, setOpenConcepts] = useState<Set<string>>(() => new Set());
  const [openBreakdowns, setOpenBreakdowns] = useState<Set<string>>(() => new Set());
  const entries = ranking.entries
    .filter((entry) => !showMonthComparison || entry.valor !== 0)
    .sort((a, b) => b.valor - a.valor);
  if (!ranking.hasGastos || !entries.length) {
    return <p>No hay gastos para mostrar.</p>;
  }

  const maxValue = Math.max(...entries.map((entry) => Math.abs(entry.valor))) || 1;
  const signedBars = entries.some((entry) => entry.valor < 0);
  const symbol = ranking.hoverSuffix.charAt(0) || '€';
  const showMonthlyMetrics = !showMonthComparison && ranking.hoverSuffix.endsWith('/mes');
  // Agregado anual: misma estructura, unidades por año (meses/12) sobre los
  // valores mensuales que ya calcula el backend.
  const yearlyMetrics = aggregation === 'año' && showMonthlyMetrics;
  const scale = yearlyMetrics ? 12 : 1;
  const unit = yearlyMetrics ? '/año' : showMonthlyMetrics ? '/mes' : '';
  const amountWidth = Math.max(...entries.map((entry) => (entry.valor * scale).toFixed(2).length)) + symbol.length;
  const now = new Date();
  const selectedMonth = comparisonMonth ?? `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`;
  const base = baseLayout();
  const histogramYAxisStep = (maxCount: number) => Math.max(1, Math.ceil(maxCount / 5));
  const dailyLayout: Partial<Layout> = {
    ...base,
    margin: { l: 48, r: 16, t: 28, b: 56 },
    xaxis: {
      ...base.xaxis,
      type: 'category',
      tickangle: 0,
      tickfont: { color: '#6F6E6A', size: 10 },
      automargin: true,
      title: { text: 'Rango del gasto neto diario', font: { size: 11 } },
    },
    yaxis: {
      ...base.yaxis,
      type: 'linear',
      rangemode: 'tozero',
      dtick: 1,
      tickformat: '.0f',
      title: { text: 'Días con movimientos', font: { size: 11 } },
    },
    showlegend: false,
  };
  function toggleConcept(concept: string) {
    setOpenConcepts((current) => {
      const next = new Set(current);
      if (next.has(concept)) next.delete(concept);
      else next.add(concept);
      return next;
    });
  }

  function toggleBreakdown(concept: string) {
    setOpenBreakdowns((current) => {
      const next = new Set(current);
      if (next.has(concept)) next.delete(concept);
      else next.add(concept);
      return next;
    });
  }

  function renderHistogram(entry: GastosRankingEntry) {
    const dailyExpensesByConcept = dailyExpenses(movements, entry.concepto);
    if (!dailyExpensesByConcept.length) {
      return <p className="gastos-hist-empty">No hay días con movimientos en el histórico.</p>;
    }
    const binCount = Math.ceil(dailyExpensesByConcept.length / 2);
    const minExpense = Math.min(...dailyExpensesByConcept);
    const maxExpense = Math.max(...dailyExpensesByConcept);
    const expenseRange = maxExpense - minExpense;
    const binSize = expenseRange > 0 ? expenseRange / binCount : Math.max(Math.abs(maxExpense) * 0.05, 0.01);
    const binStart = expenseRange > 0 ? minExpense : maxExpense - binSize;
    const counts = Array.from({ length: binCount }, () => 0);
    for (const expense of dailyExpensesByConcept) {
      const index = Math.min(binCount - 1, Math.max(0, Math.floor((expense - binStart) / binSize)));
      counts[index] += 1;
    }
    const bins = counts.map((_, index) => {
      const start = binStart + index * binSize;
      const end = index === binCount - 1 ? maxExpense : binStart + (index + 1) * binSize;
      return `${start.toFixed(2)}–${end.toFixed(2)}${symbol}`;
    });
    const traces: Data[] = [{
      x: bins,
      y: counts,
      type: 'bar',
      marker: { color: conceptColor(entry.valor, maxValue) },
      text: counts.map((count) => bins.length <= 16 && count ? String(count) : ''),
      textposition: 'outside',
      cliponaxis: false,
      textfont: { color: '#24292f', size: 10 },
      hovertemplate: `Rango: <b>%{x}</b><br>Días: <b>%{y}</b><extra></extra>`,
    } as Data];
    const tickStep = Math.max(1, Math.ceil(bins.length / 4));
    const tickIndices = bins.map((_, index) => index)
      .filter((index) => index % tickStep === 0 || index === bins.length - 1);
    const layout: Partial<Layout> = {
      ...dailyLayout,
      xaxis: {
        ...dailyLayout.xaxis,
        tickmode: 'array',
        tickvals: tickIndices.map((index) => bins[index]),
        ticktext: tickIndices.map((index) => `${(binStart + (index + 0.5) * binSize).toLocaleString('es-ES', { maximumFractionDigits: 2 })}${symbol}`),
      },
      yaxis: {
        ...dailyLayout.yaxis,
        dtick: histogramYAxisStep(Math.max(...counts)),
      },
    };
    return <PlotlyChart traces={traces} layout={layout} height={280} />;
  }

  function comparisonChips(average: number | null, current: number, previous: number, sublevel = false) {
    const historicalDifference = average === null ? null : Number((current - average).toFixed(2));
    const previousDifference = Number((current - previous).toFixed(2));
    const trendClass = (difference: number | null) => difference === null || difference === 0
      ? ''
      : difference > 0 ? 'is-spending-up' : 'is-spending-down';
    const levelClass = sublevel ? ' is-sublevel' : '';
    // Código propio del nivel subconcepto: flecha en vez de signo para no
    // confundirlo con la píldora llena del concepto.
    const diffText = (difference: number) => sublevel
      ? `${difference > 0 ? '▲' : '▼'}${Math.abs(difference).toFixed(2)}${symbol}`
      : `${difference > 0 ? '+' : ''}${difference.toFixed(2)}${symbol}`;
    return (
      <span className="gastos-comparison-chips">
        <span className={`gastos-comparison-chip ${trendClass(historicalDifference)}${levelClass}`}>
          Media histórica <strong>{average === null ? '—' : `${average.toFixed(2)}${symbol}/mes`}</strong>
          {historicalDifference !== null && historicalDifference !== 0 && <small>{diffText(historicalDifference)}</small>}
        </span>
        <span className={`gastos-comparison-chip ${trendClass(previousDifference)}${levelClass}`}>
          Mes anterior <strong>{previous.toFixed(2)}{symbol}</strong>
          {previousDifference !== 0 && <small>{diffText(previousDifference)}</small>}
        </span>
      </span>
    );
  }

  return (
    <div className={`gastos-ranking ${showMonthlyMetrics ? 'is-average' : 'is-total'}`}>
      <button
        type="button"
        className="gastos-ranking-scale"
        aria-label="Escala de raíz cuadrada: la longitud de la barra es proporcional a la raíz cuadrada del importe"
        aria-describedby="gastos-scale-explanation"
        data-tooltip="La longitud de la barra es proporcional a la raíz cuadrada del importe: un importe cuatro veces mayor dibuja el doble de longitud, no cuatro veces más."
      >
        <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" aria-hidden="true">
          <circle cx="12" cy="12" r="9" />
          <path d="M12 10.5V17M12 7.25v.5" />
        </svg>
      </button>
      <p id="gastos-scale-explanation" className="sr-only">
        La longitud de la barra es proporcional a la raíz cuadrada del importe: un importe cuatro veces mayor dibuja el doble de longitud, no cuatro veces más.
      </p>
      <div
        className={`gastos-ranking-head ${showMonthlyMetrics ? 'is-average' : showMonthComparison ? 'is-current-month' : 'is-total'}`}
        aria-hidden="true"
      >
        <span>Concepto</span>
        <span>{yearlyMetrics ? 'Media anual' : showMonthlyMetrics ? 'Media mensual' : showMonthComparison ? 'Total del mes' : 'Total'}</span>
        {showMonthlyMetrics && <span>Desviación mensual</span>}
        {showMonthComparison ? <span>Comparativa</span> : <span>Detalle</span>}
      </div>
      {entries.map((entry) => {
        const isOpen = openConcepts.has(entry.concepto);
        const isBreakdownOpen = openBreakdowns.has(entry.concepto);
        const currentComparison = comparison(movements, entry.concepto, selectedMonth);
        const breakdown = showMonthComparison
          ? monthlySubconcepts(movements, entry.concepto, selectedMonth)
          : [...entry.desglose].sort((a, b) => b.valor - a.valor);
        const signedBreakdown = breakdown.some((group) => group.valor < 0);
        const maxSubgroupValue = Math.max(0, ...breakdown.map((group) => Math.abs(group.valor))) || 1;
        const subgroupAmountWidth = Math.max(0, ...breakdown.map((group) => (group.valor * scale).toFixed(2).length))
          + symbol.length + unit.length;
        const dailyCount = showDailyDetails ? dailyExpenses(movements, entry.concepto).length : 0;
        return (
          <div className="gastos-ranking-item" key={entry.concepto}>
            <div className={`gastos-ranking-row ${showMonthlyMetrics ? 'is-average' : showMonthComparison ? 'is-current-month' : 'is-total'}`}>
              <div className="gastos-ranking-concept">
                <strong>{entry.concepto}</strong>
                {breakdown.length > 1 && (
                  <button
                    className={`gastos-breakdown-toggle ${isBreakdownOpen ? 'is-open' : ''}`}
                    type="button"
                    aria-expanded={isBreakdownOpen}
                    aria-label={`${isBreakdownOpen ? 'Ocultar' : 'Mostrar'} desglose de ${entry.concepto}`}
                    title="Desglose por subconcepto"
                    onClick={() => toggleBreakdown(entry.concepto)}
                  >
                    <span aria-hidden="true">›</span>
                  </button>
                )}
              </div>
              <div className="gastos-ranking-bar">
                <div className={`gastos-ranking-track ${signedBars ? 'is-signed' : ''}`} aria-hidden="true">
                  <span
                    style={{
                      ...barGeometry(entry.valor, maxValue, signedBars),
                      backgroundColor: conceptColor(entry.valor, maxValue),
                    }}
                  />
                </div>
                <strong style={{ width: `${amountWidth}ch` }}>{(entry.valor * scale).toFixed(2)}{symbol}</strong>
              </div>
              {showMonthlyMetrics && (
                <span className="gastos-ranking-deviation">
                  <small>σ</small> {(entry.desviacion * scale).toFixed(2)}{symbol}{unit}
                </span>
              )}
              {showMonthComparison && (
                <div className="gastos-comparison-inline">
                  {comparisonChips(currentComparison.historicalAverage, currentComparison.thisMonth, currentComparison.lastMonth)}
                </div>
              )}
              {showDailyDetails && <button
                className="btn btn-ghost btn-compact gastos-detail-toggle"
                type="button"
                aria-expanded={isOpen}
                aria-label={`${isOpen ? 'Ocultar' : 'Ver'} detalle de ${entry.concepto}`}
                onClick={() => toggleConcept(entry.concepto)}
              >
                {isOpen ? 'Ocultar detalle' : 'Ver histograma'}
              </button>}
            </div>
            {isOpen && showDailyDetails && (
              <div className="gastos-monthly-detail">
                <div className="gastos-hist-head">
                  <div className="chart-label">Distribución diaria · {entry.concepto}</div>
                  <span>{dailyCount} días con movimientos</span>
                </div>
                {renderHistogram(entry)}
              </div>
            )}
            {isBreakdownOpen && (
              <div className="gastos-subconcept-detail" aria-label={`Desglose por subconcepto de ${entry.concepto}`}>
                {breakdown.map((group, index) => {
                  const subgroupComparison = comparison(movements, entry.concepto, selectedMonth, group.subconcepto);
                  return (
                    <div className={`gastos-subconcept-row ${showMonthComparison ? 'is-current-month' : ''}`} key={group.subconcepto ?? '__otros__'}>
                      <span className="gastos-subconcept-name">{group.subconcepto ?? 'Otros'}</span>
                      <div className={`gastos-subconcept-track ${signedBreakdown ? 'is-signed' : ''}`} aria-hidden="true">
                        <span style={{
                          ...barGeometry(group.valor, maxSubgroupValue, signedBreakdown),
                          backgroundColor: subconceptColors[index % subconceptColors.length],
                        }} />
                      </div>
                      <strong style={{ width: `${subgroupAmountWidth}ch` }}>{(group.valor * scale).toFixed(2)}{symbol}{unit}</strong>
                      {showMonthComparison && (
                        <span className="gastos-subconcept-comparison">
                          {comparisonChips(subgroupComparison.historicalAverage, subgroupComparison.thisMonth, subgroupComparison.lastMonth, true)}
                        </span>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
