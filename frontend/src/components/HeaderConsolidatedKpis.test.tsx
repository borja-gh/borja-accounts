import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { HeaderConsolidatedKpis } from './HeaderConsolidatedKpis';
import { Header } from './Header';
import { Tabs } from './Tabs';
import type { AccountSummary } from '../api/types';
import { displayTipo } from '../domain/tipos';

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

    const { container } = render(<HeaderConsolidatedKpis />);

    expect(await screen.findByText('1180,00€')).toBeInTheDocument();
    expect(screen.getByText('150,00€')).toBeInTheDocument();
    expect(screen.getByText('1030,00€')).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledWith('/api/kpis/consolidated?period=mes&currency=EUR');
    const primaryMetrics = container.querySelectorAll('.header-consolidated-metrics')[0]!;
    expect(within(primaryMetrics as HTMLElement).getAllByText('Anterior')).toHaveLength(3);
    expect(within(primaryMetrics as HTMLElement).getAllByText('Media')).toHaveLength(3);
    expect(screen.getByText('↑ +50,00€')).toBeInTheDocument();
    expect(screen.getByText('↑ +80,00€')).toBeInTheDocument();
    const expenses = screen.getByText('Gastos netos').closest('.header-consolidated-metric')!;
    expect(within(expenses as HTMLElement).getByText('150,00€')).toHaveClass('neg');
    expect(within(expenses as HTMLElement).getAllByText('↓ -20,00€').every((node) => node.classList.contains('pos'))).toBe(true);
    expect(within(expenses as HTMLElement).getByText('170,00€')).toBeInTheDocument();
    expect(container.querySelector('.header-consolidated-formula')).not.toBeInTheDocument();
    fireEvent.click(screen.getAllByRole('button', { name: 'Ventana de la media histórica' })[0]);
    expect(screen.getAllByText(/Media de 6 meses completos \(2026-01 a 2026-06\)/).length).toBeGreaterThan(0);
    expect(screen.getAllByText(/Se excluyen el periodo mostrado y el primer periodo registrado si está incompleto/).length).toBeGreaterThan(0);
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
    const { container } = render(<HeaderConsolidatedKpis />);
    await screen.findAllByText('Sin histórico');
    expect(within(container.querySelectorAll('.header-consolidated-metrics')[0] as HTMLElement).getAllByText('Sin histórico')).toHaveLength(3);
    fetchMock.mockResolvedValue({ ok: true, json: async () => ({
      ...kpi, currency: 'USD', gastos: -10, gastosDelta: { diff: 20 },
      historicalAverage: { ...kpi.historicalAverage, gastos: 0, gastosDelta: { diff: -10 }, balanceDelta: { diff: 0 } },
    }) });
    fireEvent.click(screen.getByRole('button', { name: 'USD' }));
    expect(await screen.findByText('-10,00$')).toHaveClass('neg');
    const expenses = screen.getByText('Gastos netos').closest('.header-consolidated-metric')! as HTMLElement;
    expect(within(expenses).getByText('↑ +20,00$')).toHaveClass('neg');
    expect(within(expenses).getByText('↓ -10,00$')).toHaveClass('pos');
    expect(within(expenses).getByText('0,00$')).toBeInTheDocument();
    expect(screen.getByText('= 0,00$')).toHaveClass('neu');
    expect(within(container.querySelectorAll('.header-consolidated-metrics')[0] as HTMLElement).queryByText('Sin histórico')).not.toBeInTheDocument();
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
    expect(container.querySelector('.header-consolidated-formula')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Componentes de ingresos' }));
    expect(screen.getByText(/Ingresos cash 1000,00€ \+ P&L realizado 180,00€ = Ingresos 1180,00€/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Componentes de gastos netos' }));
    expect(screen.getByText(/Gasto bruto 170,00€ − Devoluciones 20,00€ = Gasto neto 150,00€/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Componentes del balance' }));
    expect(screen.getByText(/Ingresos 1180,00€ − Gasto neto 150,00€ = Balance 1030,00€/)).toBeInTheDocument();
    const flows = container.querySelector('.header-consolidated-flows-grid')! as HTMLElement;
    expect(within(flows).getByText('Ingresos ordinarios')).toBeInTheDocument();
    expect(within(flows).getByText('1000,00€')).toBeInTheDocument();
    expect(within(flows).getByText('P&L realizado')).toBeInTheDocument();
    expect(within(flows).getByText('180,00€')).toBeInTheDocument();
    expect(within(flows).getByText('Gasto bruto')).toBeInTheDocument();
    expect(within(flows).getByText('170,00€')).toBeInTheDocument();
    expect(within(flows).getByText('Devoluciones')).toBeInTheDocument();
    expect(within(flows).getByText('20,00€')).toBeInTheDocument();
    expect(within(flows).getAllByText('Anterior')).toHaveLength(4);
    expect(within(flows).queryByText('Media')).not.toBeInTheDocument();
    const gastos = screen.getByText('Gastos netos').closest('.header-consolidated-metric')! as HTMLElement;
    expect(within(gastos).queryByText('Gasto bruto')).not.toBeInTheDocument();
    expect(within(container.querySelectorAll('.header-consolidated-metrics')[0] as HTMLElement).getAllByText('Media')).toHaveLength(3);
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
    fireEvent.click(screen.getByRole('button', { name: 'Ver conciliación de Corriente en EUR' }));
    expect(screen.getByText(/Saldo inicial \+ Balance \+ Entradas − Salidas \+ Otros = Saldo final/)).toBeInTheDocument();
    expect(screen.getByText('1300,00€')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Ocultar conciliación de Corriente en EUR' }));
    expect(screen.queryByText('1300,00€')).not.toBeInTheDocument();
  });

  it('expande la conciliación de EUR y USD de la misma cuenta con signos reales', async () => {
    const fetchMock = vi.fn().mockResolvedValue({ ok: true, json: async () => ({
      ...kpi,
      desglose: [
        {
          accountId: 'mixta', name: 'Mixta', kind: 'CASH', currency: 'EUR', rate: 1,
          ingresosCash: 0, ingresosPnl: 0, gastosBrutos: 100, devoluciones: 50, gastos: 50,
          balance: -50, balanceConvertido: -50,
          conciliacion: { saldoInicial: -200, transferenciasEntrantes: 100, transferenciasSalientes: 30, otros: -10, saldoFinal: -190 },
        },
        {
          accountId: 'mixta', name: 'Mixta', kind: 'CASH', currency: 'USD', rate: 1.08,
          ingresosCash: 0, ingresosPnl: 0, gastosBrutos: 0, devoluciones: 0, gastos: 0,
          balance: 180, balanceConvertido: 194.4,
          conciliacion: { saldoInicial: 1000, transferenciasEntrantes: 200, transferenciasSalientes: 100, otros: -20, saldoFinal: 1260 },
        },
      ],
    }) });
    vi.stubGlobal('fetch', fetchMock);
    render(<HeaderConsolidatedKpis />);
    await screen.findByText('Desglose por cuenta y moneda');
    const eurButton = screen.getByRole('button', { name: 'Ver conciliación de Mixta en EUR' });
    const usdButton = screen.getByRole('button', { name: 'Ver conciliación de Mixta en USD' });
    expect(eurButton).toHaveAttribute('aria-controls', 'conciliacion-mixta:EUR');
    expect(usdButton).toHaveAttribute('aria-controls', 'conciliacion-mixta:USD');
    fireEvent.click(eurButton);
    expect(document.getElementById('conciliacion-mixta:EUR')).toBeInTheDocument();
    expect(document.getElementById('conciliacion-mixta:EUR')?.textContent).toContain('− 200,00€');
    expect(document.getElementById('conciliacion-mixta:EUR')?.textContent).toContain('− 50,00€');
    expect(document.getElementById('conciliacion-mixta:EUR')?.textContent).toContain('− 190,00€');
    expect(document.getElementById('conciliacion-mixta:EUR')?.textContent).not.toContain('+ 200,00€');
    expect(document.getElementById('conciliacion-mixta:USD')).not.toBeInTheDocument();
    fireEvent.click(usdButton);
    expect(document.getElementById('conciliacion-mixta:USD')).toBeInTheDocument();
    expect(document.getElementById('conciliacion-mixta:USD')?.textContent).toContain('+ 1000,00$');
    expect(document.getElementById('conciliacion-mixta:USD')?.textContent).toContain('1260,00$');
    fireEvent.click(screen.getByRole('button', { name: 'Ocultar conciliación de Mixta en EUR' }));
    expect(document.getElementById('conciliacion-mixta:EUR')).not.toBeInTheDocument();
    expect(document.getElementById('conciliacion-mixta:USD')).toBeInTheDocument();
  });

  it('pliega los tipos de movimiento y muestra sus ayudas', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => kpi }));
    render(<HeaderConsolidatedKpis />);
    await screen.findByText('1180,00€');
    const toggle = screen.getByRole('button', { name: /Tipos de movimiento/ });
    expect(toggle).toHaveAttribute('aria-expanded', 'false');
    expect(screen.queryByText('Nómina')).not.toBeInTheDocument();
    fireEvent.click(toggle);
    expect(toggle).toHaveAttribute('aria-expanded', 'true');
    expect(screen.getByText('Gasto bruto; una salida a una cuenta no registrada cuenta como gasto')).toBeInTheDocument();
    expect(screen.queryByText(/sin enlace|enlazad/i)).not.toBeInTheDocument();
    expect(screen.getByText('Reduce el gasto neto sin alterar el gasto bruto')).toBeInTheDocument();
    expect(screen.getAllByText('Transferencia saliente')).toHaveLength(2);
    expect(screen.getAllByText('Transferencia entrante')).toHaveLength(2);
    expect(screen.queryByText('Apuestas_r')).not.toBeInTheDocument();
    expect(screen.queryByText('Inversión_r')).not.toBeInTheDocument();
    expect(screen.getByText(displayTipo('Apuestas'))).toBeInTheDocument();
    expect(screen.getByText(displayTipo('Inversión_r'))).toBeInTheDocument();
    expect(screen.getByText(/No computa en el consolidado; solo el P&L realizado de la liquidación/)).toBeInTheDocument();
  });

  it('muestra un guion si el consolidado no está disponible', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: false, json: async () => ({ error: 'sin tipo de cambio' }) }));

    render(<HeaderConsolidatedKpis />);

    await waitFor(() => expect(screen.getByText('—')).toBeInTheDocument());
  });
});
