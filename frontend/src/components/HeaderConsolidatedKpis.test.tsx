import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { HeaderConsolidatedKpis } from './HeaderConsolidatedKpis';
import { Header } from './Header';
import { Tabs } from './Tabs';
import type { AccountSummary } from '../api/types';

const kpi = {
  currency: 'EUR', ingresos: 1180, ingresosCash: 1000, ingresosPnl: 180, gastos: 150, balance: 1030,
  ingresosDelta: { diff: 50 }, gastosDelta: { diff: -20 }, balanceDelta: { diff: 70 },
  historicalAverage: {
    periods: 6, fromYm: '2026-01', toYm: '2026-06', ingresos: 1100, gastos: 170, balance: 930,
    ingresosDelta: { diff: 80 }, gastosDelta: { diff: -20 }, balanceDelta: { diff: 100 },
  },
};

describe('HeaderConsolidatedKpis', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.useRealTimers();
  });

  it('muestra ingresos, gastos y balance consolidados del mes', async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => kpi });
    vi.stubGlobal('fetch', fetchMock);

    render(<HeaderConsolidatedKpis />);

    expect(await screen.findByText('1180,00€')).toBeInTheDocument();
    expect(screen.getByText('150,00€')).toBeInTheDocument();
    expect(screen.getByText('1030,00€')).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith('/api/kpis/consolidated?period=mes&currency=EUR');
    expect(screen.getAllByText('Anterior')).toHaveLength(3);
    expect(screen.getAllByText('Media')).toHaveLength(3);
    expect(screen.getByText('↑ +50,00€')).toBeInTheDocument();
    expect(screen.getByText('↑ +80,00€')).toBeInTheDocument();
    const expenses = screen.getByText('Gastos').closest('.header-consolidated-metric')!;
    expect(within(expenses as HTMLElement).getByText('150,00€')).toHaveClass('neg');
    expect(within(expenses as HTMLElement).getAllByText('↓ -20,00€').every((node) => node.classList.contains('pos'))).toBe(true);
    expect(within(expenses as HTMLElement).getByText('170,00€')).toBeInTheDocument();
    expect(screen.getAllByTitle(/Media de 6 meses/)).toHaveLength(3);
  });

  it('pide el periodo y la divisa elegidos; el personalizado envía el rango', async () => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date(2027, 0, 15));
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => kpi });
    vi.stubGlobal('fetch', fetchMock);
    render(<HeaderConsolidatedKpis />);
    await screen.findByText('1180,00€');

    fireEvent.click(screen.getByRole('button', { name: 'Trimestral' }));
    await waitFor(() => expect(fetchMock).toHaveBeenLastCalledWith('/api/kpis/consolidated?period=trimestre&currency=EUR'));

    fireEvent.change(screen.getByRole('combobox', { name: 'Divisa del consolidado' }), { target: { value: 'USD' } });
    await waitFor(() => expect(fetchMock).toHaveBeenLastCalledWith('/api/kpis/consolidated?period=trimestre&currency=USD'));
    fireEvent.click(screen.getByRole('button', { name: 'Anual' }));
    await waitFor(() => expect(fetchMock).toHaveBeenLastCalledWith('/api/kpis/consolidated?period=a%C3%B1o&currency=USD'));
    fireEvent.click(screen.getByRole('button', { name: 'Personalizado' }));
    const years = screen.getAllByRole('combobox', { name: 'Año' });
    const months = screen.getAllByRole('combobox', { name: 'Mes' });
    fireEvent.change(years[0], { target: { value: '2026' } });
    fireEvent.change(months[0], { target: { value: '03' } });
    fireEvent.change(years[1], { target: { value: '2026' } });
    fireEvent.change(months[1], { target: { value: '04' } });
    fireEvent.click(screen.getByRole('button', { name: 'Aplicar' }));
    await waitFor(() => expect(fetchMock).toHaveBeenLastCalledWith('/api/kpis/consolidated?period=custom&currency=USD&range=2026-03%3A2026-04'));
  });

  it('distingue la ausencia de histórico de una media a cero y conserva signos y colores', async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ ...kpi, historicalAverage: null }) });
    vi.stubGlobal('fetch', fetchMock);
    render(<HeaderConsolidatedKpis />);
    expect(await screen.findAllByText('Sin histórico')).toHaveLength(3);
    fetchMock.mockResolvedValue({ ok: true, json: async () => ({
      ...kpi, currency: 'USD', gastos: -10, gastosDelta: { diff: 20 },
      historicalAverage: { ...kpi.historicalAverage, gastos: 0, gastosDelta: { diff: -10 }, balanceDelta: { diff: 0 } },
    }) });
    fireEvent.change(screen.getByRole('combobox', { name: 'Divisa del consolidado' }), { target: { value: 'USD' } });
    expect(await screen.findByText('-10,00$')).toHaveClass('neg');
    const expenses = screen.getByText('Gastos').closest('.header-consolidated-metric')! as HTMLElement;
    expect(within(expenses).getByText('↑ +20,00$')).toHaveClass('neg');
    expect(within(expenses).getByText('↓ -10,00$')).toHaveClass('pos');
    expect(within(expenses).getByText('0,00$')).toBeInTheDocument();
    expect(screen.getByText('= 0,00$')).toHaveClass('neu');
    expect(screen.queryByText('Sin histórico')).not.toBeInTheDocument();
  });

  it('pliega capital y KPIs conservando periodo, divisa, navegación y datos de cuentas', async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => kpi });
    vi.stubGlobal('fetch', fetchMock);
    const accounts: AccountSummary[] = [
      { id: 'cash', name: 'Cash demo', kind: 'CASH', currency: 'EUR', saldo: 100 },
      { id: 'inv', name: 'Inversión demo', kind: 'INVESTMENT', currency: 'EUR', saldo: 200 },
    ];
    const onOpenTransfer = vi.fn();
    const onChange = vi.fn();
    render(<>
      <Header accounts={accounts} onOpenTransfer={onOpenTransfer} />
      <Tabs accounts={accounts} account="cash" onChange={onChange} onOpenNewAccount={vi.fn()} />
      <main>Movimientos de Cash demo</main>
    </>);
    await screen.findByText('1180,00€');
    fireEvent.click(screen.getByRole('button', { name: 'Trimestral' }));
    fireEvent.change(screen.getByRole('combobox', { name: 'Divisa del consolidado' }), { target: { value: 'USD' } });
    await waitFor(() => expect(fetchMock).toHaveBeenLastCalledWith('/api/kpis/consolidated?period=trimestre&currency=USD'));
    const calls = fetchMock.mock.calls.length;
    fireEvent.click(screen.getByRole('button', { name: 'Reducir resumen de todas las cuentas' }));
    const expand = screen.getByRole('button', { name: 'Expandir resumen de todas las cuentas' });
    expect(expand).toHaveAttribute('aria-expanded', 'false');
    expect(document.getElementById(expand.getAttribute('aria-controls')!)).not.toBeVisible();
    expect(screen.getByText('1180,00€')).not.toBeVisible();
    expect(screen.getByText('Total EUR')).not.toBeVisible();
    expect(screen.getByText('Movimientos de Cash demo')).toBeVisible();
    fireEvent.click(screen.getByRole('button', { name: /Inversión demo/ }));
    expect(onChange).toHaveBeenCalledWith('inv');
    fireEvent.click(screen.getByRole('button', { name: /Transferencia/ }));
    expect(onOpenTransfer).toHaveBeenCalledOnce();
    fireEvent.click(expand);
    expect(screen.getByRole('button', { name: 'Reducir resumen de todas las cuentas' })).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByRole('button', { name: 'Trimestral' })).toHaveClass('active');
    expect(screen.getByRole('combobox', { name: 'Divisa del consolidado' })).toHaveValue('USD');
    expect(screen.getByText('1180,00€')).toBeVisible();
    expect(fetchMock).toHaveBeenCalledTimes(calls);
  });

  it('muestra un guion si el consolidado no está disponible', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, json: async () => ({ error: 'sin tipo de cambio' }) }));

    render(<HeaderConsolidatedKpis />);

    await waitFor(() => expect(screen.getByText('—')).toBeInTheDocument());
  });
});
