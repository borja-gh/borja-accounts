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
      devoluciones: [40, 30, 10], gastos: [60, -30, 50], balance: [440, 230, 250],
    }} currency="USD" />);
    const [, traces, layout] = newPlot.mock.calls[0];
    expect(traces).toHaveLength(4);
    expect(traces.map((trace: { type: string; name: string }) => [trace.type, trace.name])).toEqual([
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
    for (const trace of traces) {
      expect(trace).not.toHaveProperty('text');
      expect(trace).not.toHaveProperty('textposition');
      expect(trace).not.toHaveProperty('cliponaxis');
    }
  });

  it('compara enero con diciembre del año anterior y respeta el salto de línea en customdata', () => {
    render(<MensualChart report={{
      meses: ['2025-12', '2026-01', '2026-02'], ingresos: [0, 0, 0], gastosBrutos: [0, 0, 0],
      devoluciones: [0, 0, 0], gastos: [0, 0, 0], balance: [100, 250, 200],
    }} />);
    const [, traces] = newPlot.mock.calls[0];
    expect(traces[3].customdata).toEqual(['', '<br>Vs. mes anterior: +150.00€', '<br>Vs. mes anterior: -50.00€']);
    expect(traces[3].hovertemplate).toContain('%{customdata}');
  });

  it('no compara saltos ni inventa cero cuando falta el mes natural anterior', () => {
    render(<MensualChart report={{
      meses: ['2026-01', '2026-03'], ingresos: [0, 0], gastosBrutos: [0, 0],
      devoluciones: [0, 0], gastos: [0, 0], balance: [10, 20],
    }} />);
    const [, traces] = newPlot.mock.calls[0];
    expect(traces[3].customdata).toEqual(['', '']);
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
    expect(layout.barmode).toBe('group');
  });
});
