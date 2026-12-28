import { act, fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { fetchGastosEvolucion } from '../../api/client';
import type { GastosEvolucionReport, Movement } from '../../api/types';
import { GastosEvolucionSection } from './GastosEvolucionSection';

const newPlot = vi.fn();
vi.mock('plotly.js-dist-min', () => ({ default: { newPlot: (...args: unknown[]) => newPlot(...args), purge: vi.fn() } }));
vi.mock('../../api/client', () => ({ fetchGastosEvolucion: vi.fn() }));

const report: GastosEvolucionReport = {
  meses: ['2026-08', '2026-09', '2026-10'],
  gastosBrutos: [30, 0, 60], devoluciones: [0, 0, 15], gastos: [30, 0, 45],
  conceptos: [
    { concepto: 'Comida', gastosBrutos: [30, 0, 40], devoluciones: [0, 0, 15], gastos: [30, 0, 25], subconceptos: [
      { subconcepto: 'Super', gastosBrutos: [30, 0, 20], devoluciones: [0, 0, 0], gastos: [30, 0, 20] },
      { subconcepto: null, gastosBrutos: [0, 0, 15], devoluciones: [0, 0, 15], gastos: [0, 0, 0] },
      { subconcepto: 'Otros', gastosBrutos: [0, 0, 5], devoluciones: [0, 0, 0], gastos: [0, 0, 5] },
    ] },
    { concepto: 'Ocio', gastosBrutos: [0, 0, 20], devoluciones: [0, 0, 0], gastos: [0, 0, 20], subconceptos: [{ subconcepto: null, gastosBrutos: [0, 0, 20], devoluciones: [0, 0, 0], gastos: [0, 0, 20] }] },
  ],
};
const props = { account: 'cash', currency: 'USD', movements: [], reloadToken: 0 };
const latestTraces = () => newPlot.mock.calls.at(-1)?.[1] as any[];
const traceNames = () => latestTraces().map((trace) => trace.name);
const button = (name: string) => screen.getByRole('button', { name });

describe('GastosEvolucionSection', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(fetchGastosEvolucion).mockResolvedValue(report);
  });

  it('muestra las tres series por defecto con colores y el neto discontinua', async () => {
    render(<GastosEvolucionSection {...props} />);
    await waitFor(() => expect(traceNames()).toEqual(['Gastos brutos', 'Devoluciones', 'Gasto neto']));
    expect(latestTraces()[0].y).toEqual([30, 0, 60]);
    expect(latestTraces()[1].y).toEqual([0, 0, 15]);
    expect(latestTraces()[2].y).toEqual([30, 0, 45]);
    expect(latestTraces()[0].line.color).toBe('#d92d20');
    expect(latestTraces()[1].line.color).toBe('#1f77b4');
    expect(latestTraces()[2].line.color).toBe('#7c3aed');
    expect(latestTraces()[2].line.dash).toBe('dash');
    expect(latestTraces()[0].hovertemplate).toContain('Gastos brutos:');
    expect(latestTraces()[0].hovertemplate).toContain('$');
    for (const name of ['Gastos brutos', 'Devoluciones', 'Gasto neto']) {
      expect(button(name)).toHaveAttribute('aria-pressed', 'true');
    }
    expect(screen.queryByRole('radiogroup')).not.toBeInTheDocument();
  });

  it('permite las siete combinaciones no vacías e impide apagar la última serie', async () => {
    render(<GastosEvolucionSection {...props} />);
    await waitFor(() => expect(traceNames()).toHaveLength(3));
    const combos: string[][] = [
      ['Devoluciones', 'Gasto neto'],
      ['Gasto neto'],
      ['Devoluciones', 'Gasto neto'],
      ['Gastos brutos', 'Gasto neto'],
      ['Gasto neto'],
      ['Gastos brutos'],
      ['Devoluciones'],
      ['Gastos brutos', 'Devoluciones'],
      ['Gastos brutos', 'Devoluciones', 'Gasto neto'],
    ];
    for (const expected of combos) {
      const current = new Set(traceNames());
      for (const name of ['Gastos brutos', 'Devoluciones', 'Gasto neto']) {
        if (!current.has(name) && expected.includes(name)) fireEvent.click(button(name));
      }
      for (const name of ['Gastos brutos', 'Devoluciones', 'Gasto neto']) {
        if (current.has(name) && !expected.includes(name)) fireEvent.click(button(name));
      }
      expect(traceNames()).toEqual(expected);
    }
    fireEvent.click(button('Gastos brutos'));
    fireEvent.click(button('Devoluciones'));
    expect(traceNames()).toEqual(['Gasto neto']);
    fireEvent.click(button('Gasto neto'));
    expect(traceNames()).toEqual(['Gasto neto']);
    expect(button('Gasto neto')).toHaveAttribute('aria-pressed', 'true');
    expect(fetchGastosEvolucion).toHaveBeenCalledTimes(1);
  });

  it('las entradas de leyenda son botones enfocables para teclado', async () => {
    render(<GastosEvolucionSection {...props} />);
    await waitFor(() => expect(traceNames()).toHaveLength(3));
    const toggle = button('Devoluciones');
    toggle.focus();
    expect(toggle).toHaveFocus();
    fireEvent.click(toggle);
    expect(traceNames()).toEqual(['Gastos brutos', 'Gasto neto']);
  });

  it('conserva la visibilidad al cambiar concepto y subconcepto, incluido sin subconcepto', async () => {
    render(<GastosEvolucionSection {...props} />);
    await waitFor(() => expect(traceNames()).toHaveLength(3));
    fireEvent.click(button('Devoluciones'));
    fireEvent.change(screen.getByLabelText('Concepto'), { target: { value: 'Comida' } });
    expect(traceNames()).toEqual(['Gastos brutos', 'Gasto neto']);
    expect(latestTraces().map((trace) => trace.y)).toEqual([[30, 0, 40], [30, 0, 25]]);
    fireEvent.change(screen.getByLabelText('Subconcepto'), { target: { value: 'null' } });
    expect(latestTraces().map((trace) => trace.y)).toEqual([[0, 0, 15], [0, 0, 0]]);
    expect(button('Devoluciones')).toHaveAttribute('aria-pressed', 'false');
    fireEvent.click(button('Devoluciones'));
    expect(latestTraces().map((trace) => trace.y)).toEqual([[0, 0, 15], [0, 0, 15], [0, 0, 0]]);
    expect(fetchGastosEvolucion).toHaveBeenCalledTimes(1);
  });

  it('distingue el neto del bruto cuando coinciden, con signo y divisa de la cuenta', async () => {
    vi.mocked(fetchGastosEvolucion).mockResolvedValue({
      ...report, gastosBrutos: [100, 0, 0], devoluciones: [0, 0, 60], gastos: [100, 0, -60],
    });
    render(<GastosEvolucionSection {...props} />);
    await waitFor(() => expect(traceNames()).toHaveLength(3));
    expect(latestTraces()[0].y).toEqual([100, 0, 0]);
    expect(latestTraces()[2].y).toEqual([100, 0, -60]);
    expect(latestTraces()[2].line.dash).toBe('dash');
    expect(latestTraces()[2].hovertemplate).toContain('$');
  });

  it('conserva la visibilidad al cambiar el rango sin duplicar la leyenda de Plotly', async () => {
    render(<GastosEvolucionSection {...props} movements={[{ Fecha: '2026-01-01' } as Movement]} />);
    await waitFor(() => expect(traceNames()).toHaveLength(3));
    fireEvent.click(button('Gastos brutos'));
    fireEvent.click(screen.getByRole('button', { name: '2026' }));
    await waitFor(() => expect(fetchGastosEvolucion).toHaveBeenLastCalledWith('cash', { type: 'year', year: 2026 }, undefined));
    await waitFor(() => expect(traceNames()).toEqual(['Devoluciones', 'Gasto neto']));
    expect(newPlot.mock.calls.at(-1)?.[2].showlegend).toBe(false);
  });

  it('permite total, concepto y subconcepto y conserva ceros', async () => {
    render(<GastosEvolucionSection {...props} />);
    await waitFor(() => expect(traceNames()).toHaveLength(3));
    expect(screen.getByLabelText('Subconcepto')).toBeDisabled();
    fireEvent.change(screen.getByLabelText('Concepto'), { target: { value: 'Comida' } });
    expect(latestTraces().map((trace) => trace.y)).toEqual([[30, 0, 40], [0, 0, 15], [30, 0, 25]]);
    fireEvent.change(screen.getByLabelText('Subconcepto'), { target: { value: '"Otros"' } });
    expect(latestTraces().map((trace) => trace.y)).toEqual([[0, 0, 5], [0, 0, 0], [0, 0, 5]]);
    fireEvent.change(screen.getByLabelText('Concepto'), { target: { value: '' } });
    expect(latestTraces().map((trace) => trace.y)).toEqual([[30, 0, 60], [0, 0, 15], [30, 0, 45]]);
    expect(fetchGastosEvolucion).toHaveBeenCalledTimes(1);
  });

  it('refresca tras mutaciones y vuelve al total si desaparece el concepto seleccionado', async () => {
    const { rerender } = render(<GastosEvolucionSection {...props} />);
    await waitFor(() => expect(newPlot).toHaveBeenCalled());
    fireEvent.change(screen.getByLabelText('Concepto'), { target: { value: 'Comida' } });
    vi.mocked(fetchGastosEvolucion).mockResolvedValue({ ...report, gastosBrutos: [0, 0, 20], devoluciones: [0, 0, 0], gastos: [0, 0, 20], conceptos: [report.conceptos[1]] });
    rerender(<GastosEvolucionSection {...props} reloadToken={1} />);
    await waitFor(() => {
      expect(screen.getByLabelText('Concepto')).toHaveValue('');
      expect(latestTraces().map((trace) => trace.y)).toEqual([[0, 0, 20], [0, 0, 0], [0, 0, 20]]);
    });
  });

  it('descarta respuestas antiguas al cambiar el rango', async () => {
    let resolveOld!: (value: GastosEvolucionReport) => void;
    vi.mocked(fetchGastosEvolucion).mockReturnValueOnce(new Promise((resolve) => { resolveOld = resolve; }));
    render(<GastosEvolucionSection {...props} movements={[{ Fecha: '2026-01-01' } as Movement]} />);
    fireEvent.click(screen.getByRole('button', { name: '2026' }));
    await waitFor(() => expect(newPlot).toHaveBeenCalled());
    expect(fetchGastosEvolucion).toHaveBeenLastCalledWith('cash', { type: 'year', year: 2026 }, undefined);
    await act(async () => resolveOld({ meses: [], gastosBrutos: [], devoluciones: [], gastos: [], conceptos: [] }));
    expect(screen.queryByText('No hay gastos para mostrar.')).not.toBeInTheDocument();
    expect(traceNames()).toEqual(['Gastos brutos', 'Devoluciones', 'Gasto neto']);
  });

  it('muestra estados vacío y de error', async () => {
    vi.mocked(fetchGastosEvolucion).mockResolvedValue({ meses: [], gastosBrutos: [], devoluciones: [], gastos: [], conceptos: [] });
    const { rerender } = render(<GastosEvolucionSection {...props} />);
    expect(await screen.findByText('No hay gastos para mostrar.')).toBeInTheDocument();
    vi.mocked(fetchGastosEvolucion).mockRejectedValue(new Error('offline'));
    rerender(<GastosEvolucionSection {...props} reloadToken={1} />);
    expect(await screen.findByRole('alert')).toHaveTextContent('No se pudo cargar');
  });
});
