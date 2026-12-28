import { render } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { backendFixture } from '../../test/goldenMaster';
import { MensualChart } from './MensualChart';

const newPlot = vi.fn();
vi.mock('plotly.js-dist-min', () => ({
  default: { newPlot: (...args: unknown[]) => newPlot(...args), purge: vi.fn() },
}));

describe('MensualChart', () => {
  beforeEach(() => newPlot.mockClear());

  it('dibuja cuatro series agrupadas en orden, con neto de balance y delta solo contra el mes natural anterior', () => {
    render(<MensualChart report={{
      meses: ['2026-09', '2026-10', '2026-11'], ingresos: [500, 200, 300], gastosBrutos: [100, 0, 60],
      devoluciones: [40, 30, 10], gastos: [60, -30, 50], balance: [440, 230, 250], mediaBalance: 306.67,
    }} currency="USD" />);
    const [, traces, layout] = newPlot.mock.calls[0];
    expect(traces).toHaveLength(6);
    expect(traces.slice(0, 4).map((trace: { type: string; name: string }) => [trace.type, trace.name])).toEqual([
      ['bar', 'Gastos brutos'], ['bar', 'Ingresos'], ['bar', 'Devoluciones'], ['bar', 'Neto total'],
    ]);
    expect(traces[0].y).toEqual([-100, 0, -60]);
    expect(traces[0].customdata).toEqual([100, 0, 60]);
    expect(traces[1].y).toEqual([500, 200, 300]);
    expect(traces[2].y).toEqual([40, 30, 10]);
    expect(traces[3].y).toEqual([440, 230, 250]);
    expect(traces[0].hovertemplate).toContain('Gastos brutos:');
    expect(traces[0].hovertemplate).toContain('%{customdata');
    expect(traces[0].hovertemplate).toContain('$');
    expect(traces[3].hovertemplate).toContain('Neto total:');
    expect(traces[3].customdata).toEqual(['', '<br>Vs. mes anterior: -210.00$', '<br>Vs. mes anterior: +20.00$']);
    expect(layout.barmode).toBe('group');
    expect(layout.showlegend).toBe(true);
    expect(layout.hovermode).toBe('x unified');
    for (const trace of traces.slice(0, 4)) {
      expect(trace).not.toHaveProperty('text');
      expect(trace).not.toHaveProperty('textposition');
      expect(trace).not.toHaveProperty('cliponaxis');
    }
    expect(traces[5]).toMatchObject({
      type: 'scatter', mode: 'lines', xaxis: 'x2', x: [-0.5, 2.5], y: [306.67, 306.67],
      name: 'Media neta · 306,67$', showlegend: true, hoverinfo: 'skip',
      line: { color: '#8a8d93', width: 1.5, dash: 'dot' },
    });
    expect(layout.shapes).toBeUndefined();
    expect(layout.annotations).toBeUndefined();
    expect(layout.margin).toMatchObject({ t: 56 });
    expect(layout.legend).toMatchObject({ orientation: 'h', x: 0, xanchor: 'left', y: 1, yanchor: 'bottom' });
  });

  it('reserva los cuatro huecos con ancho y offset fijos en cada barra', () => {
    render(<MensualChart report={{
      meses: ['2026-09', '2026-10'], ingresos: [500, 200], gastosBrutos: [100, 0],
      devoluciones: [40, 30], gastos: [60, -30], balance: [440, 230], mediaBalance: null,
    }} />);
    const [, traces] = newPlot.mock.calls[0];
    const expectedOffsets = [-0.414375, -0.201875, 0.010625, 0.223125];
    for (const [index, trace] of traces.slice(0, 4).entries()) {
      expect(trace.width).toBeCloseTo(0.19125);
      expect(trace.offset).toBeCloseTo(expectedOffsets[index]);
      expect(trace.offset + trace.width / 2).toBeCloseTo((index - 1.5) * 0.2125);
    }
    expect(traces[4].x).toEqual([0.31875, 1.31875]);
  });

  it('conecta los extremos violetas sobre la cuarta barra, enlazada en leyenda y sin duplicar en hover', () => {
    render(<MensualChart report={{
      meses: ['2026-09', '2026-10'], ingresos: [500, 200], gastosBrutos: [100, 0],
      devoluciones: [40, 30], gastos: [60, -30], balance: [440, 230], mediaBalance: null,
    }} />);
    const [, traces, layout] = newPlot.mock.calls[0];
    const line = traces[4];
    expect(line.type).toBe('scatter');
    expect(line.mode).toBe('lines');
    expect(line.x).toEqual([0.31875, 1.31875]);
    expect(line.y).toEqual([440, 230]);
    expect(line.xaxis).toBe('x2');
    expect(line.legendgroup).toBe('neto-total');
    expect(line.showlegend).toBe(false);
    expect(line.hoverinfo).toBe('skip');
    expect(line.line.dash).toBe('dash');
    expect(traces[3].legendgroup).toBe('neto-total');
    expect(layout.xaxis2).toMatchObject({ overlaying: 'x', range: [-0.5, 1.5], showticklabels: false });
    expect(layout.shapes).toBeUndefined();
    expect(layout.annotations).toBeUndefined();
  });

  it('compara enero con diciembre del año anterior y respeta el salto de línea en customdata', () => {
    render(<MensualChart report={{
      meses: ['2025-12', '2026-01', '2026-02'], ingresos: [0, 0, 0], gastosBrutos: [0, 0, 0],
      devoluciones: [0, 0, 0], gastos: [0, 0, 0], balance: [100, 250, 200], mediaBalance: 183.33,
    }} />);
    const [, traces] = newPlot.mock.calls[0];
    expect(traces[3].customdata).toEqual(['', '<br>Vs. mes anterior: +150.00€', '<br>Vs. mes anterior: -50.00€']);
    expect(traces[3].hovertemplate).toContain('%{customdata}');
  });

  it('no compara saltos ni inventa cero cuando falta el mes natural anterior', () => {
    render(<MensualChart report={{
      meses: ['2026-01', '2026-03'], ingresos: [0, 0], gastosBrutos: [0, 0],
      devoluciones: [0, 0], gastos: [0, 0], balance: [10, 20], mediaBalance: 15,
    }} />);
    const [, traces] = newPlot.mock.calls[0];
    expect(traces[3].customdata).toEqual(['', '']);
  });

  it('muestra la media cero en periodos de varios meses y la omite con mediaBalance null', () => {
    const base = {
      ingresos: [0, 0], gastosBrutos: [0, 0], devoluciones: [0, 0], gastos: [0, 0], balance: [0, 0],
    };
    const { unmount } = render(<MensualChart report={{ ...base, meses: ['2026-09', '2026-10'], mediaBalance: 0 }} />);
    const mediaZero = newPlot.mock.calls.at(-1)?.[1][5];
    expect(mediaZero).toMatchObject({ name: 'Media neta · 0,00€', showlegend: true, hoverinfo: 'skip', y: [0, 0] });
    expect(newPlot.mock.calls.at(-1)?.[2].shapes).toBeUndefined();
    expect(newPlot.mock.calls.at(-1)?.[2].annotations).toBeUndefined();
    unmount();
    render(<MensualChart report={{ ...base, meses: ['2026-09', '2026-10'], mediaBalance: null }} />);
    expect(newPlot.mock.calls.at(-1)?.[1]).toHaveLength(5);
    expect(newPlot.mock.calls.at(-1)?.[2].shapes).toBeUndefined();
    expect(newPlot.mock.calls.at(-1)?.[2].annotations).toBeUndefined();
  });

  it('coincide con el backend del golden master en las cuatro series', () => {
    const report = backendFixture.cash1_mensual_evolucion_all;
    render(<MensualChart report={report} />);
    const [, traces, layout] = newPlot.mock.calls[0];
    expect(traces[0].y).toEqual(report.gastosBrutos.map((value: number) => (value === 0 ? 0 : -value)));
    expect(traces[1].y).toEqual(report.ingresos);
    expect(traces[2].y).toEqual(report.devoluciones);
    expect(traces[3].y).toEqual(report.balance);
    expect(traces[3].customdata[0]).toBe('');
    expect(traces[3].customdata[1]).toBe('<br>Vs. mes anterior: -105.00€');
    expect(traces[4].x).toEqual(report.meses.map((_: string, index: number) => index + 0.31875));
    expect(traces[4].y).toEqual(report.balance);
    expect(layout.barmode).toBe('group');
    expect(layout.shapes).toBeUndefined();
    expect(layout.annotations).toBeUndefined();
    expect(traces[5]).toMatchObject({
      type: 'scatter', mode: 'lines', xaxis: 'x2',
      x: [-0.5, report.meses.length - 0.5], y: [report.mediaBalance, report.mediaBalance],
      name: `Media neta · ${report.mediaBalance.toLocaleString('es-ES', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}€`,
      showlegend: true, hoverinfo: 'skip', line: { dash: 'dot' },
    });
  });
});
