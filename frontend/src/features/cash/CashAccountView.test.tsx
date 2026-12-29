import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { CashAccountView } from './CashAccountView';
import type { GastosRankingSection } from '../../api/types';
import { backendFixture } from '../../test/goldenMaster';
import { ToastProvider } from '../../components/ToastContext';
import { useAccountData } from '../movimientos/useAccountData';
import { useAccountKpis } from '../kpis/useAccountKpis';
import { MovimientosSection } from '../movimientos/MovimientosSection';

vi.mock('../kpis/useAccountKpis', () => ({
  useAccountKpis: vi.fn(() => ({ kpi: null, reload: vi.fn() })),
}));
vi.mock('../movimientos/useAccountData', () => ({
  useAccountData: vi.fn(() => ({ data: [], reload: vi.fn() })),
}));
vi.mock('../gastos/useGastosMesActual', () => ({
  useGastosMesActual: () => ({ report: null, reload: vi.fn() }),
}));
vi.mock('../movimientos/MovimientosSection', () => ({ MovimientosSection: vi.fn(() => null) }));
vi.mock('plotly.js-dist-min', () => ({ default: { newPlot: vi.fn(), purge: vi.fn() } }));

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.mocked(useAccountData).mockReturnValue({ data: [], reload: vi.fn() });
});

describe('CashAccountView expense periods', () => {
  it('pide el mes pasado completo como total y conserva el modo histórico al volver', async () => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date(2027, 0, 1, 0, 30));
    const source = backendFixture.cash1_gastos_ranking_all_media.ranking as GastosRankingSection;
    const fetch = vi.fn(async (path: string) => ({
      ok: true,
      json: async () => {
        if (path.endsWith('/expense-exports')) return { folder: null, pending: [], history: [], firstMonth: null };
        const params = new URL(path, 'http://localhost').searchParams;
        return { ranking: params.get('range') === 'custom'
          ? { ...source, hasGastos: false, entries: [] }
          : { ...source, hoverSuffix: params.get('mode') === 'media' ? '€/mes' : '€' } };
      },
    }));
    vi.stubGlobal('fetch', fetch);
    render(<ToastProvider><CashAccountView account={{ id: 'cash', name: 'Cash', kind: 'CASH', currency: 'EUR', saldo: 0, visiblePanels: ['expenses'] }} onDataChanged={vi.fn()} /></ToastProvider>);

    await screen.findByText('Media mensual');
    fireEvent.click(screen.getByRole('button', { name: 'Total' }));
    await waitFor(() => expect(fetch).toHaveBeenCalledWith('/api/accounts/cash/gastos-ranking?range=all&mode=total'));
    fireEvent.click(screen.getByRole('button', { name: 'Mes anterior' }));
    await waitFor(() => expect(fetch).toHaveBeenCalledWith('/api/accounts/cash/gastos-ranking?range=custom&mode=total&year=2026-12%3A2026-12'));
    expect(screen.getByRole('button', { name: 'Mes anterior' })).toHaveClass('active');
    expect(screen.queryByRole('button', { name: 'Media/mes' })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Este mes' }));
    await waitFor(() => expect(fetch).toHaveBeenCalledWith('/api/accounts/cash/gastos-ranking?range=1m&mode=total'));
    fireEvent.click(screen.getByRole('button', { name: 'Histórico' }));
    await waitFor(() => expect(screen.getByRole('button', { name: 'Total' })).toHaveClass('active'));
    fireEvent.click(screen.getByRole('button', { name: 'Media/mes' }));
    await screen.findByText('Media mensual');
  });

  it('consulta un mes individual y un hueco sin cambiar los filtros de otros paneles', async () => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date(2028, 0, 1, 0, 30));
    const movements = [
      { Fecha: '2026-10-10', Tipo: 'Gasto', Total: 20, Subconcepto: 'Cena' },
      { Fecha: '2026-12-01', Tipo: 'Gasto', Total: 100, Subconcepto: 'Cena' },
      { Fecha: '2026-12-31 23:59:59', Tipo: 'Devolución', Total: 30, Subconcepto: 'Cena' },
      { Fecha: '2027-01-01', Tipo: 'Gasto', Total: 50, Subconcepto: 'Cena' },
      { Fecha: '2027-01-31 23:59:59', Tipo: 'Devolución', Total: 80, Subconcepto: null },
      { Fecha: '2027-03-01', Tipo: 'Gasto', Total: 900, Subconcepto: 'Cena' },
    ].map((item, _idx) => ({ ...item, Concepto: 'Salida', Saldo: 0, _idx }));
    vi.mocked(useAccountData).mockReturnValue({ data: movements, reload: vi.fn() });
    const source = backendFixture.cash1_gastos_ranking_all_media.ranking as GastosRankingSection;
    const ranking = { ...source, entries: [{ ...source.entries[0], concepto: 'Salida', valor: -30 }] };
    const fetch = vi.fn(async (path: string) => ({
      ok: true,
      json: async () => {
        if (path.endsWith('/expense-exports')) return { folder: null, pending: [], history: [], firstMonth: null };
        if (path.includes('/saldo-evolucion')) return backendFixture.cash1_saldo_evolucion_all;
        if (path.includes('/mensual-evolucion')) return backendFixture.cash1_mensual_evolucion_all;
        if (path.includes('/apuestas')) return backendFixture.cash1_apuestas_report_3m;
        if (path.includes('/gastos-evolucion')) return {
          meses: ['2027-01'], gastosBrutos: [50], devoluciones: [80], gastos: [-30],
          conceptos: [{ concepto: 'Salida', gastosBrutos: [50], devoluciones: [80], gastos: [-30], subconceptos: [] }],
        };
        const params = new URL(path, 'http://localhost').searchParams;
        return { ranking: params.get('year') === '2027-02:2027-02'
          ? { ...ranking, hasGastos: false, entries: [] }
          : { ...ranking, hoverSuffix: params.get('mode') === 'media' ? '€/mes' : '€' } };
      },
    }));
    vi.stubGlobal('fetch', fetch);
    const { container } = render(<ToastProvider><CashAccountView account={{
      id: 'cash', name: 'Cash', kind: 'CASH', currency: 'EUR', saldo: 0,
      visiblePanels: ['expenses', 'cash_balance', 'monthly', 'expense_evolution', 'bets'],
    }} onDataChanged={vi.fn()} /></ToastProvider>);

    await screen.findByText('Media mensual');
    const evolution = within(await screen.findByRole('region', { name: 'Evolución del gasto mensual', busy: false }));
    const legend = within(evolution.getByRole('group', { name: 'Series visibles' }));
    expect(legend.getAllByRole('button', { pressed: true })).toHaveLength(3);
    fireEvent.click(legend.getByRole('button', { name: 'Devoluciones' }));
    const otherRequests = () => fetch.mock.calls.map(([path]) => path).filter((path) => !path.includes('/gastos-ranking'));
    const initialOtherRequests = otherRequests();
    fireEvent.click(screen.getByRole('button', { name: 'Ver detalle de Salida' }));
    expect(screen.getByText('Distribución diaria · Salida')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Elegir mes' }));
    fireEvent.change(screen.getByRole('combobox', { name: 'Año' }), { target: { value: '2027' } });
    fireEvent.change(screen.getByRole('combobox', { name: 'Mes' }), { target: { value: '01' } });
    fireEvent.click(screen.getByRole('button', { name: 'Aplicar' }));

    await waitFor(() => expect(fetch).toHaveBeenCalledWith('/api/accounts/cash/gastos-ranking?range=custom&mode=total&year=2027-01%3A2027-01'));
    expect(screen.getByRole('button', { name: 'ene 2027' })).toHaveClass('active');
    expect(screen.queryByText('Distribución diaria · Salida')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Media/mes' })).not.toBeInTheDocument();
    expect(screen.queryByText(/σ/)).not.toBeInTheDocument();
    const row = container.querySelector('.gastos-ranking-row')!;
    expect(row.querySelector('.gastos-ranking-bar strong')).toHaveTextContent('-30.00€');
    const chips = row.querySelectorAll('.gastos-comparison-chip');
    expect(chips[0]).toHaveTextContent('Media histórica 30.00€/mes-60.00€');
    expect(chips[1]).toHaveTextContent('Mes anterior 70.00€-100.00€');
    fireEvent.click(screen.getByRole('button', { name: 'Mostrar desglose de Salida' }));
    const dinner = screen.getByText('Cena').closest('.gastos-subconcept-row')!;
    expect(dinner.querySelector('strong')).toHaveTextContent('50.00€');
    expect(dinner.querySelectorAll('.gastos-comparison-chip')[1]).toHaveTextContent('Mes anterior 70.00€▼20.00€');
    expect(screen.getByText('Otros').closest('.gastos-subconcept-row')?.querySelector('strong')).toHaveTextContent('-80.00€');

    fireEvent.click(screen.getByRole('button', { name: 'ene 2027' }));
    fireEvent.change(screen.getByRole('combobox', { name: 'Mes' }), { target: { value: '02' } });
    fireEvent.click(screen.getByRole('button', { name: 'Aplicar' }));
    expect(await screen.findByText('No hay gastos para mostrar.')).toBeInTheDocument();
    expect(fetch).toHaveBeenCalledWith('/api/accounts/cash/gastos-ranking?range=custom&mode=total&year=2027-02%3A2027-02');
    expect(screen.getByRole('button', { name: 'feb 2027' })).toHaveClass('active');
    expect(legend.getByRole('button', { name: 'Devoluciones', pressed: false })).toBeInTheDocument();
    expect(otherRequests()).toEqual(initialOtherRequests);
    expect(useAccountKpis).toHaveBeenLastCalledWith('cash', { type: 'mes' }, undefined);
    expect(vi.mocked(MovimientosSection).mock.calls.at(-1)?.[0].data).toBe(movements);

    fireEvent.click(screen.getByRole('button', { name: 'Histórico' }));
    await screen.findByText('Media mensual');
    expect(screen.getByRole('button', { name: 'Media/mes' })).toHaveClass('active');
    expect(screen.getByRole('button', { name: 'Ocultar detalle de Salida' })).toBeInTheDocument();
    expect(screen.getByText('Distribución diaria · Salida')).toBeInTheDocument();
    expect(otherRequests()).toEqual(initialOtherRequests);
  });
});
