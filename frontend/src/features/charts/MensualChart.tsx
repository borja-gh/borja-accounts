import type { Data, Layout } from 'plotly.js-dist-min';
import type { MensualEvolucionReport } from '../../api/types';
import { PlotlyChart } from '../../components/PlotlyChart';
import { CURRENCY_SUFFIX } from '../../lib/format';
import { baseLayout } from './baseLayout';

function previousMonth(ym: string): string {
  const [year, month] = ym.split('-').map(Number);
  const date = new Date(year, month - 2, 1);
  return `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, '0')}`;
}

const BARGAP = 0.15;
const BARGROUPGAP = 0.1;
const BAR_COUNT = 4;
const BAR_STEP = (1 - BARGAP) / BAR_COUNT;
const BAR_WIDTH = BAR_STEP * (1 - BARGROUPGAP);
const FOURTH_BAR_OFFSET = ((BAR_COUNT - 1) / 2) * BAR_STEP;
const barSlot = (index: number) => ({
  width: BAR_WIDTH,
  offset: (index - (BAR_COUNT - 1) / 2) * BAR_STEP - BAR_WIDTH / 2,
});

export function MensualChart({ report, currency = 'EUR' }: { report: MensualEvolucionReport; currency?: string }) {
  const L = baseLayout();
  const symbol = CURRENCY_SUFFIX[currency] ?? currency;
  const netoDelta = report.meses.map((month, index) => {
    const previousIndex = report.meses.indexOf(previousMonth(month));
    if (previousIndex < 0) return '';
    const delta = Math.round((report.balance[index] - report.balance[previousIndex]) * 100) / 100;
    return `<br>Vs. mes anterior: ${delta >= 0 ? '+' : ''}${delta.toFixed(2)}${symbol}`;
  });
  const mediaBalance = report.mediaBalance;
  const showMedia = mediaBalance != null && Number.isFinite(mediaBalance);

  const traces: Data[] = [
    {
      x: report.meses,
      y: report.gastosBrutos.map((g) => (g === 0 ? 0 : -g)),
      type: 'bar',
      name: 'Gastos brutos',
      marker: { color: 'rgba(207,34,46,.55)' }, ...barSlot(0),
      customdata: report.gastosBrutos,
      hovertemplate: `Gastos brutos: <b>%{customdata:,.2f}${symbol}</b><extra></extra>`,
    } as Data,
    {
      x: report.meses,
      y: report.ingresos,
      type: 'bar',
      name: 'Ingresos',
      marker: { color: 'rgba(26,127,55,.65)' }, ...barSlot(1),
      hovertemplate: `Ingresos: <b>%{y:,.2f}${symbol}</b><extra></extra>`,
    } as Data,
    {
      x: report.meses,
      y: report.devoluciones,
      type: 'bar',
      name: 'Devoluciones',
      marker: { color: 'rgba(31,119,180,.65)' }, ...barSlot(2),
      hovertemplate: `Devoluciones: <b>%{y:,.2f}${symbol}</b><extra></extra>`,
    } as Data,
    {
      x: report.meses,
      y: report.balance,
      type: 'bar',
      name: 'Neto total',
      legendgroup: 'neto-total',
      marker: { color: 'rgba(124,58,237,.65)' }, ...barSlot(3),
      customdata: netoDelta,
      hovertemplate: `Neto total: <b>%{y:,.2f}${symbol}</b>%{customdata}<extra></extra>`,
    } as Data,
    {
      x: report.meses.map((_, index) => index + FOURTH_BAR_OFFSET),
      y: report.balance,
      type: 'scatter',
      mode: 'lines',
      xaxis: 'x2',
      name: 'Neto total',
      legendgroup: 'neto-total',
      showlegend: false,
      hoverinfo: 'skip',
      line: { color: 'rgba(124,58,237,1)', width: 2, dash: 'dash' },
    } as Data,
    ...(showMedia
      ? [
          {
            x: [-0.5, Math.max(report.meses.length - 0.5, 0.5)],
            y: [mediaBalance, mediaBalance],
            type: 'scatter',
            mode: 'lines',
            xaxis: 'x2',
            name: `Media neta · ${mediaBalance.toLocaleString('es-ES', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}${symbol}`,
            showlegend: true,
            hoverinfo: 'skip',
            line: { color: '#8a8d93', width: 1.5, dash: 'dot' },
          } as Data,
        ]
      : []),
  ];

  const layout: Partial<Layout> = {
    ...L,
    margin: { ...L.margin, t: 56 },
    legend: { ...L.legend, x: 0, xanchor: 'left' as const, y: 1, yanchor: 'bottom' as const },
    showlegend: true,
    barmode: 'group',
    bargap: BARGAP,
    bargroupgap: BARGROUPGAP,
    xaxis: { ...L.xaxis, type: 'category', nticks: 5, tickangle: 0, automargin: true },
    xaxis2: {
      overlaying: 'x',
      range: [-0.5, Math.max(report.meses.length - 0.5, 0.5)],
      showticklabels: false,
      showgrid: false,
      zeroline: false,
      showline: false,
      fixedrange: true,
    },
    yaxis: { ...L.yaxis, ticksuffix: symbol, zeroline: true, zerolinecolor: 'rgba(0,0,0,.1)' },
  };

  return <PlotlyChart traces={traces} layout={layout} />;
}
