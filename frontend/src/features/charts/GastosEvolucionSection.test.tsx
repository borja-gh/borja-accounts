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
const latestTrace = () => newPlot.mock.calls.at(-1)?.[1][0];

describe('GastosEvolucionSection', () => {
  beforeEach(() => {
    vi.clearAllMocks();
    vi.mocked(fetchGastosEvolucion).mockResolvedValue(report);
  });

  it('empieza en gastos brutos y alterna devoluciones y neto sin refetch', async () => {
    render(<GastosEvolucionSection {...props} />);
    await waitFor(() => expect(latestTrace()?.y).toEqual([30, 0, 60]));
    expect(screen.getByRole('radio', { name: 'Gastos brutos' })).toHaveAttribute('aria-checked', 'true');
    expect(screen.getByText(/Gastos brutos mensuales/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('radio', { name: 'Devoluciones' }));
    expect(latestTrace().y).toEqual([0, 0, 15]);
    fireEvent.click(screen.getByRole('radio', { name: 'Gasto neto' }));
    expect(latestTrace().y).toEqual([30, 0, 45]);
    expect(screen.getByText(/Gasto neto mensual/)).toBeInTheDocument();
    expect(fetchGastosEvolucion).toHaveBeenCalledTimes(1);
  });

  it('conserva concepto y subconcepto, incluido sin subconcepto, al cambiar de vista', async () => {
    render(<GastosEvolucionSection {...props} />);
    await waitFor(() => expect(latestTrace()?.y).toEqual([30, 0, 60]));
    fireEvent.change(screen.getByLabelText('Concepto'), { target: { value: 'Comida' } });
    expect(latestTrace().y).toEqual([30, 0, 40]);
    fireEvent.change(screen.getByLabelText('Subconcepto'), { target: { value: 'null' } });
    expect(latestTrace().y).toEqual([0, 0, 15]);
    fireEvent.click(screen.getByRole('radio', { name: 'Devoluciones' }));
    expect(latestTrace().y).toEqual([0, 0, 15]);
    fireEvent.click(screen.getByRole('radio', { name: 'Gasto neto' }));
    expect(latestTrace().y).toEqual([0, 0, 0]);
    fireEvent.click(screen.getByRole('radio', { name: 'Gastos brutos' }));
    expect(screen.getByLabelText('Subconcepto')).toHaveValue('null');
    expect(latestTrace().y).toEqual([0, 0, 15]);
    expect(fetchGastosEvolucion).toHaveBeenCalledTimes(1);
  });

  it('representa meses de devoluciones con gasto neto negativo', async () => {
    vi.mocked(fetchGastosEvolucion).mockResolvedValue({
      ...report, gastosBrutos: [100, 0, 0], devoluciones: [0, 0, 60], gastos: [100, 0, -60],
    });
    render(<GastosEvolucionSection {...props} />);
    await waitFor(() => expect(latestTrace()?.y).toEqual([100, 0, 0]));
    fireEvent.click(screen.getByRole('radio', { name: 'Gasto neto' }));
    expect(latestTrace().y).toEqual([100, 0, -60]);
  });

  it('mueve el foco con las flechas del teclado en el selector', async () => {
    render(<GastosEvolucionSection {...props} />);
    await waitFor(() => expect(latestTrace()).toBeDefined());
    const brutos = screen.getByRole('radio', { name: 'Gastos brutos' });
    fireEvent.keyDown(brutos, { key: 'ArrowRight' });
    expect(screen.getByRole('radio', { name: 'Devoluciones' })).toHaveFocus();
    expect(latestTrace().y).toEqual([0, 0, 15]);
  });

  it('permite total, concepto y subconcepto, conserva ceros y usa la divisa de la cuenta', async () => {
    render(<GastosEvolucionSection {...props} />);
    await waitFor(() => expect(latestTrace()?.y).toEqual([30, 0, 60]));
    expect(latestTrace().hovertemplate).toContain('$');
    expect(screen.getByLabelText('Subconcepto')).toBeDisabled();
    fireEvent.change(screen.getByLabelText('Concepto'), { target: { value: 'Comida' } });
    expect(latestTrace().y).toEqual([30, 0, 40]);
    fireEvent.change(screen.getByLabelText('Subconcepto'), { target: { value: 'null' } });
    expect(latestTrace().y).toEqual([0, 0, 15]);
    fireEvent.change(screen.getByLabelText('Subconcepto'), { target: { value: '"Otros"' } });
    expect(latestTrace().y).toEqual([0, 0, 5]);
    fireEvent.change(screen.getByLabelText('Concepto'), { target: { value: 'Ocio' } });
    expect(screen.getByLabelText('Subconcepto')).toHaveValue('');
    expect(latestTrace().y).toEqual([0, 0, 20]);
    fireEvent.change(screen.getByLabelText('Concepto'), { target: { value: '' } });
    expect(latestTrace().y).toEqual([30, 0, 60]);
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
      expect(latestTrace()?.y).toEqual([0, 0, 20]);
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
    expect(latestTrace().y).toEqual(report.gastosBrutos);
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
