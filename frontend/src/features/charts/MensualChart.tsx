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

export function MensualChart({ report, currency = 'EUR' }: { report: MensualEvolucionReport; currency?: string }) {
  const L = baseLayout();
  const symbol = CURRENCY_SUFFIX[currency] ?? currency;
  const netoDelta = report.meses.map((month, index) => {
    const previousIndex = report.meses.indexOf(previousMonth(month));
    if (previousIndex < 0) return '';
    const delta = Math.round((report.balance[index] - report.balance[previousIndex]) * 100) / 100;
    return `<br>Vs. mes anterior: ${delta >= 0 ? '+' : ''}${delta.toFixed(2)}${symbol}`;
  });

  const traces: Data[] = [
    {
      x: report.meses,
      y: report.gastosBrutos.map((g) => (g === 0 ? 0 : -g)),
      type: 'bar',
      name: 'Gastos brutos',
      marker: { color: 'rgba(207,34,46,.55)' },
      customdata: report.gastosBrutos,
      hovertemplate: `Gastos brutos: <b>%{customdata:,.2f}${symbol}</b><extra></extra>`,
    } as Data,
    {
      x: report.meses,
      y: report.ingresos,
      type: 'bar',
      name: 'Ingresos',
      marker: { color: 'rgba(26,127,55,.65)' },
      hovertemplate: `Ingresos: <b>%{y:,.2f}${symbol}</b><extra></extra>`,
    } as Data,
    {
      x: report.meses,
      y: report.devoluciones,
      type: 'bar',
      name: 'Devoluciones',
      marker: { color: 'rgba(31,119,180,.65)' },
      hovertemplate: `Devoluciones: <b>%{y:,.2f}${symbol}</b><extra></extra>`,
    } as Data,
    {
      x: report.meses,
      y: report.balance,
      type: 'bar',
      name: 'Neto total',
      marker: { color: 'rgba(124,58,237,.65)' },
      customdata: netoDelta,
      hovertemplate: `Neto total: <b>%{y:,.2f}${symbol}</b>%{customdata}<extra></extra>`,
    } as Data,
  ];

  const layout: Partial<Layout> = {
    ...L,
    showlegend: true,
    barmode: 'group',
    bargap: 0.15,
    bargroupgap: 0.1,
    xaxis: { ...L.xaxis, type: 'category', nticks: 5, tickangle: 0, automargin: true },
    yaxis: { ...L.yaxis, ticksuffix: symbol, zeroline: true, zerolinecolor: 'rgba(0,0,0,.1)' },
  };

  return <PlotlyChart traces={traces} layout={layout} />;
}
