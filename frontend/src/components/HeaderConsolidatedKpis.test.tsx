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

    const currency = screen.getByRole('group', { name: 'Divisa del consolidado' });
    expect(within(currency).getByRole('button', { name: 'EUR' })).toHaveAttribute('aria-pressed', 'true');
    fireEvent.click(within(currency).getByRole('button', { name: 'USD' }));
    expect(within(currency).getByRole('button', { name: 'USD' })).toHaveAttribute('aria-pressed', 'true');
    expect(within(currency).getByRole('button', { name: 'EUR' })).toHaveAttribute('aria-pressed', 'false');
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
    fireEvent.click(screen.getByRole('button', { name: 'USD' }));
    expect(await screen.findByText('-10,00$')).toHaveClass('neg');
    const expenses = screen.getByText('Gastos').closest('.header-consolidated-metric')! as HTMLElement;
    expect(within(expenses).getByText('↑ +20,00$')).toHaveClass('neg');
    expect(within(expenses).getByText('↓ -10,00$')).toHaveClass('pos');
    expect(within(expenses).getByText('0,00$')).toBeInTheDocument();
    expect(screen.getByText('= 0,00$')).toHaveClass('neu');
    expect(screen.queryByText('Sin histórico')).not.toBeInTheDocument();
  });

  it('pliega el capital conservando la navegación y los datos de cuentas', () => {
    const accounts: AccountSummary[] = [
      { id: 'cash', name: 'Cash demo', kind: 'CASH', currency: 'EUR', saldo: 100 },
      { id: 'inv', name: 'Inversión demo', kind: 'INVESTMENT', currency: 'EUR', saldo: 200 },
    ];
    const onOpenTransfer = vi.fn();
    const onChange = vi.fn();
    render(<>
      <Header accounts={accounts} onOpenTransfer={onOpenTransfer} onOpenSettings={vi.fn()} />
      <Tabs accounts={accounts} account="cash" onChange={onChange} onOpenNewAccount={vi.fn()} />
      <main>Movimientos de Cash demo</main>
    </>);
    fireEvent.click(screen.getByRole('button', { name: 'Reducir resumen de todas las cuentas' }));
    const expand = screen.getByRole('button', { name: 'Expandir resumen de todas las cuentas' });
    expect(expand).toHaveAttribute('aria-expanded', 'false');
    expect(document.getElementById(expand.getAttribute('aria-controls')!)).not.toBeVisible();
    expect(screen.getByText('Total EUR')).not.toBeVisible();
    expect(screen.getByText('Movimientos de Cash demo')).toBeVisible();
    fireEvent.click(screen.getByRole('button', { name: /Inversión demo/ }));
    expect(onChange).toHaveBeenCalledWith('inv');
    fireEvent.click(screen.getByRole('button', { name: /Transferencia/ }));
    expect(onOpenTransfer).toHaveBeenCalledOnce();
    fireEvent.click(expand);
    expect(screen.getByRole('button', { name: 'Reducir resumen de todas las cuentas' })).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByText('Total EUR')).toBeVisible();
  });

  it('separa ingresos cash y P&L y muestra gasto bruto, devoluciones y neto con su fórmula', async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => ({
      ...kpi,
      gastosBrutos: 170, devoluciones: 20,
      gastosBrutosDelta: { diff: -10 }, devolucionesDelta: { diff: 5 },
      ingresosCashDelta: { diff: 40 }, ingresosPnlDelta: { diff: 10 },
    }) });
    vi.stubGlobal('fetch', fetchMock);
    const { container } = render(<HeaderConsolidatedKpis />);
    await screen.findByText('1180,00€');
    expect(container.querySelector('.header-consolidated-formula')?.textContent)
      .toContain('Balance = Ingresos cash + P&L realizado − (Gasto bruto − Devoluciones)');
    expect(container.querySelector('.header-consolidated-formula')?.textContent)
      .toContain('1000,00€ + 180,00€ − (170,00€ − 20,00€) = 1030,00€');
    const ingresos = screen.getByText('Ingresos').closest('.header-consolidated-metric')! as HTMLElement;
    expect(within(ingresos).getByText('Ingresos cash')).toBeInTheDocument();
    expect(within(ingresos).getByText('1000,00€')).toBeInTheDocument();
    expect(within(ingresos).getByText('P&L realizado')).toBeInTheDocument();
    expect(within(ingresos).getByText('180,00€')).toBeInTheDocument();
    const gastos = screen.getByText('Gastos').closest('.header-consolidated-metric')! as HTMLElement;
    expect(within(gastos).getByText('Gasto bruto')).toBeInTheDocument();
    expect(within(gastos).getAllByText('170,00€')).toHaveLength(2);
    expect(within(gastos).getByText('Devoluciones')).toBeInTheDocument();
    expect(within(gastos).getByText('20,00€')).toBeInTheDocument();
    expect(gastos.textContent).toContain('170,00€ − 20,00€ = Gasto neto 150,00€');
    expect(screen.getAllByText('Anterior')).toHaveLength(3);
    expect(screen.getAllByText('Media')).toHaveLength(3);
    expect(screen.queryByRole('table', { name: /Desglose/ })).not.toBeInTheDocument();
  });

  it('muestra el desglose por cuenta y moneda y la conciliación desplegable', async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => ({
      ...kpi,
      desglose: [
        {
          accountId: 'cash-eur', name: 'Corriente', kind: 'CASH', currency: 'EUR', rate: 1,
          ingresosCash: 1000, ingresosPnl: 0, gastosBrutos: 170, devoluciones: 20, gastos: 150,
          balance: 850, balanceConvertido: 850,
          conciliacion: { saldoInicial: 500, transferenciasEntrantes: 100, transferenciasSalientes: 50, otros: 0, saldoFinal: 1300 },
        },
        {
          accountId: 'inv-usd', name: 'Cartera USD', kind: 'INVESTMENT', currency: 'USD', rate: 1.08,
          ingresosCash: 0, ingresosPnl: 180, gastosBrutos: 0, devoluciones: 0, gastos: 0,
          balance: 180, balanceConvertido: 194.4,
          conciliacion: { saldoInicial: 1000, transferenciasEntrantes: 200, transferenciasSalientes: 100, otros: -20, saldoFinal: 1260 },
        },
      ],
    }) });
    vi.stubGlobal('fetch', fetchMock);
    render(<HeaderConsolidatedKpis />);
    await screen.findByText('Desglose por cuenta y moneda');
    expect(screen.getByText('Corriente')).toBeInTheDocument();
    expect(screen.getByText('Cartera USD')).toBeInTheDocument();
    expect(screen.getByText('1,0800')).toBeInTheDocument();
    expect(screen.getByText('194,40€')).toBeInTheDocument();
    expect(screen.queryByText('Conciliación de saldo')).not.toBeInTheDocument();
    fireEvent.click(screen.getAllByRole('button', { name: 'Ver conciliación' })[0]);
    expect(screen.getByText(/Saldo inicial \+ Balance \+ Entradas − Salidas \+ Otros = Saldo final/)).toBeInTheDocument();
    expect(screen.getByText('1300,00€')).toBeInTheDocument();
    fireEvent.click(screen.getAllByRole('button', { name: 'Ocultar conciliación' })[0]);
    expect(screen.queryByText('1300,00€')).not.toBeInTheDocument();
  });

  it('muestra un guion si el consolidado no está disponible', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, json: async () => ({ error: 'sin tipo de cambio' }) }));

    render(<HeaderConsolidatedKpis />);

    await waitFor(() => expect(screen.getByText('—')).toBeInTheDocument());
  });
});
