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

  it('dibuja tres series agrupadas sin solape: ingresos, gastos brutos hacia abajo y devoluciones', () => {
    render(<MensualChart report={{
      meses: ['2026-09', '2026-10'], ingresos: [500, 200], gastosBrutos: [100, 0],
      devoluciones: [40, 30], gastos: [60, -30], balance: [440, 230],
    }} currency="USD" />);
    const [, traces, layout] = newPlot.mock.calls[0];
    expect(traces).toHaveLength(3);
    expect(traces.map((trace: { type: string; name: string }) => [trace.type, trace.name])).toEqual([
      ['bar', 'Ingresos'], ['bar', 'Gastos brutos'], ['bar', 'Devoluciones'],
    ]);
    expect(traces[0].y).toEqual([500, 200]);
    expect(traces[1].y).toEqual([-100, 0]);
    expect(traces[1].customdata).toEqual([100, 0]);
    expect(traces[2].y).toEqual([40, 30]);
    expect(traces[0].hovertemplate).toContain('Ingresos:');
    expect(traces[0].hovertemplate).toContain('$');
    expect(traces[1].hovertemplate).toContain('Gastos brutos:');
    expect(traces[1].hovertemplate).toContain('%{customdata');
    expect(traces[1].hovertemplate).toContain('$');
    expect(traces[2].hovertemplate).toContain('Devoluciones:');
    expect(layout.barmode).toBe('group');
    expect(layout.showlegend).toBe(true);
    expect(layout.hovermode).toBe('x unified');
    for (const trace of traces) {
      expect(trace).not.toHaveProperty('text');
      expect(trace).not.toHaveProperty('textposition');
      expect(trace).not.toHaveProperty('cliponaxis');
    }
  });

  it('coincide con el backend del golden master en las tres series', () => {
    const report = backendFixture.cash1_mensual_evolucion_all;
    render(<MensualChart report={report} />);
    const [, traces, layout] = newPlot.mock.calls[0];
    expect(traces[0].y).toEqual(report.ingresos);
    expect(traces[1].y).toEqual(report.gastosBrutos.map((value: number) => -value));
    expect(traces[2].y).toEqual(report.devoluciones);
    expect(layout.barmode).toBe('group');
  });
});
