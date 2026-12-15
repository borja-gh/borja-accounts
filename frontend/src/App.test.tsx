import { render, screen, fireEvent } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import App from './App';
import { fetchAccounts } from './api/client';
import type { AccountSummary } from './api/types';

vi.mock('./api/client', () => ({
  fetchAccounts: vi.fn(),
  fetchPuntualSubconceptos: vi.fn(async () => ({ subconceptos: [] })),
}));
vi.mock('./features/kpis/useAccountKpis', () => ({
  useAccountKpis: () => ({ kpi: null, reload: vi.fn() }),
}));
vi.mock('./features/kpis/useInvestmentKpis', () => ({
  useInvestmentKpis: () => ({ kpi: null, reload: vi.fn() }),
}));
vi.mock('./features/kpis/useConsolidatedKpis', () => ({
  useConsolidatedKpis: () => null,
}));
vi.mock('./features/movimientos/useAccountData', () => ({
  useAccountData: () => ({ data: null, reload: vi.fn() }),
}));
vi.mock('./features/filters/useRangeReport', () => ({
  useRangeReport: () => ({ report: null, reload: vi.fn() }),
}));
vi.mock('./features/gastos/useGastosMesActual', () => ({
  useGastosMesActual: () => ({ report: null, reload: vi.fn() }),
}));

const ACCOUNT: AccountSummary = {
  id: 'cash1', name: 'Cuenta 1', kind: 'CASH', currency: 'EUR', saldo: 100, visiblePanels: ['assistant'],
};

describe('App', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('con la BD vacía muestra el onboarding y el CTA abre el modal de alta', async () => {
    vi.mocked(fetchAccounts).mockResolvedValue([]);
    render(<App />);

    expect(await screen.findByText('Aún no tienes ninguna cuenta')).toBeInTheDocument();

    fireEvent.click(screen.getByText('+ Crear tu primera cuenta'));
    expect(screen.getByText('+ Nueva cuenta')).toBeInTheDocument();
  });

  it('con cuentas existentes no muestra el onboarding', async () => {
    vi.mocked(fetchAccounts).mockResolvedValue([ACCOUNT]);
    render(<App />);

    await screen.findAllByText(ACCOUNT.name);
    expect(screen.queryByText('Aún no tienes ninguna cuenta')).not.toBeInTheDocument();
    expect(screen.queryByText('Asistente financiero')).not.toBeInTheDocument();
  });

  it.each(['CASH', 'INVESTMENT'] as const)('abre una vista legacy sin controles del asistente en %s', async (kind) => {
    vi.mocked(fetchAccounts).mockResolvedValue([{ ...ACCOUNT, kind }]);
    render(<App />);

    expect(await screen.findByRole('heading', { name: ACCOUNT.name })).toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /(?:Ocultar|Mostrar) agente/ })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Configurar asistente' })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Ajustes' })).toBeInTheDocument();
  });

  it('el engranaje abre el panel de ajustes con sus secciones y Esc lo cierra devolviendo el foco', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => ({ tokens: [] }) }));
    vi.mocked(fetchAccounts).mockResolvedValue([ACCOUNT]);
    render(<App />);

    await screen.findByRole('heading', { name: ACCOUNT.name });
    const gear = screen.getByRole('button', { name: 'Ajustes' });
    gear.focus();
    fireEvent.click(gear);

    expect(screen.getByRole('dialog', { name: 'Ajustes' })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Cuenta', level: 3 })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'KPIs generales', level: 3 })).toBeInTheDocument();
    expect(screen.getByRole('heading', { name: 'Agentes', level: 3 })).toBeInTheDocument();
    expect(screen.queryByRole('checkbox', { name: 'Resumen general' })).not.toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Cuenta' }));
    expect(await screen.findByRole('checkbox', { name: 'Resumen general' })).toBeInTheDocument();

    fireEvent.click(screen.getByRole('button', { name: 'Agentes' }));
    await screen.findByText('No hay tokens emitidos.');
    expect(screen.queryByRole('checkbox', { name: 'Resumen general' })).not.toBeInTheDocument();

    fireEvent.keyDown(document, { key: 'Escape' });
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(document.activeElement).toBe(gear);
  });

  it('muestra un estado de carga mientras llegan las cuentas', async () => {
    vi.mocked(fetchAccounts).mockReturnValue(new Promise(() => {}));
    render(<App />);

    expect(screen.getByRole('status')).toHaveTextContent('Cargando cuentas');
    expect(screen.queryByText('Aún no tienes ninguna cuenta')).not.toBeInTheDocument();
  });

  it('si falla la carga muestra un error accionable y permite reintentar', async () => {
    vi.mocked(fetchAccounts).mockRejectedValueOnce(new Error('Connection failed'));
    vi.mocked(fetchAccounts).mockResolvedValue([ACCOUNT]);
    render(<App />);

    expect(await screen.findByRole('alert')).toHaveTextContent('No se pudo conectar con el servidor local');

    fireEvent.click(screen.getByRole('button', { name: 'Reintentar' }));

    await screen.findByRole('heading', { name: ACCOUNT.name });
    expect(screen.queryByRole('alert')).not.toBeInTheDocument();
  });
});
