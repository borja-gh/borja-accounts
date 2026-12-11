import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { CashAccountView } from './CashAccountView';
import type { GastosRankingSection } from '../../api/types';
import { backendFixture } from '../../test/goldenMaster';
import { ToastProvider } from '../../components/ToastContext';

vi.mock('../kpis/useAccountKpis', () => ({
  useAccountKpis: () => ({ kpi: null, reload: vi.fn() }),
}));
vi.mock('../movimientos/useAccountData', () => ({
  useAccountData: () => ({ data: [], reload: vi.fn() }),
}));
vi.mock('../gastos/useGastosMesActual', () => ({
  useGastosMesActual: () => ({ report: null, reload: vi.fn() }),
}));
vi.mock('../gastos/ExpenseRecurrenceSection', () => ({ ExpenseRecurrenceSection: () => null }));
vi.mock('../movimientos/MovimientosSection', () => ({ MovimientosSection: () => null }));
vi.mock('plotly.js-dist-min', () => ({ default: { newPlot: vi.fn(), purge: vi.fn() } }));

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe('CashAccountView expense periods', () => {
  it('pide el mes pasado completo como total y conserva el modo histórico al volver', async () => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date(2027, 0, 1, 0, 30));
    const source = backendFixture.cash1_gastos_ranking_all_media.ranking as GastosRankingSection;
    const fetch = vi.fn(async (path: string) => ({
      json: async () => {
        const params = new URL(path, 'http://localhost').searchParams;
        return { ranking: params.get('range') === 'custom'
          ? { ...source, hasGastos: false, entries: [] }
          : { ...source, hoverSuffix: params.get('mode') === 'media' ? '€/mes' : '€' } };
      },
    }));
    vi.stubGlobal('fetch', fetch);
    render(<ToastProvider><CashAccountView account={{ id: 'cash', name: 'Cash', kind: 'CASH', currency: 'EUR', saldo: 0, visiblePanels: ['expenses'] }} assistantEnabled={false} onDataChanged={vi.fn()} /></ToastProvider>);

    await screen.findByText('Media mensual');
    fireEvent.click(screen.getByRole('button', { name: 'Total' }));
    await waitFor(() => expect(fetch).toHaveBeenCalledWith('/api/accounts/cash/gastos-ranking?range=all&mode=total'));
    fireEvent.click(screen.getByRole('button', { name: 'Mes pasado' }));
    await waitFor(() => expect(fetch).toHaveBeenCalledWith('/api/accounts/cash/gastos-ranking?range=custom&mode=total&year=2026-12%3A2026-12'));
    expect(screen.getByRole('button', { name: 'Mes pasado' })).toHaveClass('active');
    expect(screen.queryByRole('button', { name: 'Media/mes' })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Este mes' }));
    await waitFor(() => expect(fetch).toHaveBeenCalledWith('/api/accounts/cash/gastos-ranking?range=1m&mode=total'));
    fireEvent.click(screen.getByRole('button', { name: 'Histórico' }));
    await waitFor(() => expect(screen.getByRole('button', { name: 'Total' })).toHaveClass('active'));
    fireEvent.click(screen.getByRole('button', { name: 'Media/mes' }));
    await screen.findByText('Media mensual');
  });
});
