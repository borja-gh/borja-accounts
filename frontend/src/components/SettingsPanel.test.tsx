import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { SettingsPanel } from './SettingsPanel';
import { ToastProvider } from './ToastContext';
import type { AccountSummary } from '../api/types';

const consolidatedKpi = {
  currency: 'EUR', ingresos: 1180, ingresosCash: 1000, ingresosPnl: 180, gastos: 150, balance: 1030,
  ingresosDelta: { diff: 50 }, gastosDelta: { diff: -20 }, balanceDelta: { diff: 70 },
  historicalAverage: null,
};

const accounts: AccountSummary[] = [
  { id: 'cash', name: 'Cash demo', kind: 'CASH', currency: 'EUR', saldo: 100 },
];

function renderPanel(selected: AccountSummary | null = accounts[0], onClose = vi.fn()) {
  vi.stubGlobal('fetch', vi.fn().mockResolvedValue({ ok: true, json: async () => consolidatedKpi }));
  return render(
    <ToastProvider>
      <SettingsPanel open accounts={accounts} selected={selected} onDataChanged={vi.fn()} onConverted={vi.fn()} onClose={onClose} />
    </ToastProvider>,
  );
}

describe('SettingsPanel', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it('abre en KPIs generales con pestañas accesibles y cambia con flechas', async () => {
    renderPanel();
    const tablist = screen.getByRole('tablist', { name: 'Secciones de ajustes' });
    expect(tablist).toBeInTheDocument();
    expect(screen.getByRole('tab', { name: 'KPIs generales' })).toHaveAttribute('aria-selected', 'true');
    await screen.findByText('1180,00€');
    fireEvent.keyDown(screen.getByRole('tab', { name: 'KPIs generales' }), { key: 'ArrowRight' });
    expect(screen.getByRole('tab', { name: 'Cuenta' })).toHaveAttribute('aria-selected', 'true');
    expect(screen.getByRole('tab', { name: 'Cuenta' })).toHaveFocus();
    expect(screen.getByText('Divisa')).toBeInTheDocument();
    fireEvent.keyDown(screen.getByRole('tab', { name: 'Cuenta' }), { key: 'End' });
    expect(screen.getByRole('tab', { name: 'Agentes' })).toHaveAttribute('aria-selected', 'true');
  });

  it('mantiene título, pestañas y contenido como hermanos, con el scroll en el cuerpo', async () => {
    const { container } = renderPanel();
    const panel = container.querySelector('.settings-panel')!;
    const children = Array.from(panel.children);
    expect(children.map((child) => child.className)).toEqual([
      'settings-panel-head', 'settings-tabs', 'settings-panel-body',
    ]);
    expect(children[0].querySelector('h2')).toHaveTextContent('Ajustes');
    expect(children[1].querySelectorAll('.settings-tab')).toHaveLength(3);
  });

  it('cierra con Escape y devuelve el foco al elemento previo', async () => {
    const onClose = vi.fn();
    const trigger = document.createElement('button');
    trigger.textContent = 'Ajustes';
    document.body.appendChild(trigger);
    trigger.focus();
    const utils = renderPanel(accounts[0], onClose);
    await screen.findByText('1180,00€');
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(onClose).toHaveBeenCalledOnce();
    utils.rerender(
      <ToastProvider>
        <SettingsPanel open={false} accounts={accounts} selected={accounts[0]} onDataChanged={vi.fn()} onConverted={vi.fn()} onClose={onClose} />
      </ToastProvider>,
    );
    expect(trigger).toHaveFocus();
    trigger.remove();
  });

  it('omite la pestaña Cuenta sin cuenta seleccionada', async () => {
    renderPanel(null);
    expect(screen.queryByRole('tab', { name: 'Cuenta' })).not.toBeInTheDocument();
    await screen.findByText('1180,00€');
    expect(screen.getByRole('tab', { name: 'KPIs generales' })).toHaveAttribute('aria-selected', 'true');
  });

  it('previsualiza la conversión a mixta y confirma con PUT de divisa', async () => {
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (String(url).includes('currency-options')) {
        return { ok: true, json: async () => ({
          currency: 'EUR', revertTo: null, blockedReason: null,
          byCurrency: {
            EUR: { movementCount: 3, holdingCount: 0, balance: 100 },
            USD: { movementCount: 0, holdingCount: 0, balance: 0 },
          },
        }) };
      }
      return { ok: true, json: async () => (init?.method === 'PUT' ? { ok: true, id: 'cash' } : consolidatedKpi) };
    });
    vi.stubGlobal('fetch', fetchMock);
    render(
      <ToastProvider>
        <SettingsPanel open accounts={accounts} selected={accounts[0]} onDataChanged={vi.fn()} onConverted={vi.fn()} onClose={vi.fn()} />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByRole('tab', { name: 'Cuenta' }));
    const convert = await screen.findByRole('button', { name: 'Convertir a mixta EUR/USD' });
    await waitFor(() => expect(convert).not.toBeDisabled());
    fireEvent.click(convert);
    expect(screen.getByText(/100,00€ · 3 movimientos · 0 lotes/)).toBeInTheDocument();
    expect(screen.getByText('La moneda de los apuntes no cambia: los importes existentes conservan su divisa; solo se habilita la segunda divisa.')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Confirmar' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      '/api/accounts/cash',
      expect.objectContaining({ method: 'PUT', body: JSON.stringify({ currency: 'MIXED' }) }),
    ));
  });

  it('bloquea la confirmación y muestra el motivo cuando currency-options lo impide', async () => {
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      if (String(url).includes('currency-options')) {
        return { ok: true, json: async () => ({
          currency: 'EUR', revertTo: null, blockedReason: 'Hay movimientos en USD',
          byCurrency: {
            EUR: { movementCount: 1, holdingCount: 0, balance: 10 },
            USD: { movementCount: 2, holdingCount: 0, balance: 20 },
          },
        }) };
      }
      return { ok: true, json: async () => consolidatedKpi };
    }));
    render(
      <ToastProvider>
        <SettingsPanel open accounts={accounts} selected={accounts[0]} onDataChanged={vi.fn()} onConverted={vi.fn()} onClose={vi.fn()} />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByRole('tab', { name: 'Cuenta' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Convertir a mixta EUR/USD' }));
    expect(screen.getByRole('alert')).toHaveTextContent('Motivo de bloqueo: Hay movimientos en USD');
    expect(screen.getByRole('button', { name: 'Confirmar' })).toBeDisabled();
  });

  it('muestra saldos nativos, caja y en carteras de una mixta de inversión y revierte', async () => {
    const mixed: AccountSummary = { id: 'inv', name: 'Inv demo', kind: 'INVESTMENT', currency: 'MIXED', balances: { EUR: 100, USD: 50 } };
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (String(url).includes('currency-options')) {
        return { ok: true, json: async () => ({
          currency: 'MIXED', revertTo: 'EUR', blockedReason: null,
          byCurrency: {
            EUR: { movementCount: 2, holdingCount: 1, balance: 100 },
            USD: { movementCount: 0, holdingCount: 0, balance: 50 },
          },
        }) };
      }
      if (String(url).includes('investment-kpis')) {
        return { ok: true, json: async () => ({ saldo: 100, saldoPreventa: 100, caja: 40, aportado: 0, aportadoDelta: { diff: 0 }, enCarteras: 60, enCarterasCount: 1, pnl: 0, pnlDelta: { diff: 0 } }) };
      }
      return { ok: true, json: async () => (init?.method === 'PUT' ? { ok: true, id: 'inv' } : consolidatedKpi) };
    });
    vi.stubGlobal('fetch', fetchMock);
    render(
      <ToastProvider>
        <SettingsPanel open accounts={[mixed]} selected={mixed} onDataChanged={vi.fn()} onConverted={vi.fn()} onClose={vi.fn()} />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByRole('tab', { name: 'Cuenta' }));
    expect(await screen.findByText('100,00€')).toBeInTheDocument();
    expect(screen.getByText('50,00$')).toBeInTheDocument();
    expect(await screen.findByText(/Caja 40,00€ · En carteras 60,00€/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Revertir a EUR' }));
    expect(screen.getByText(/50,00\$ · 0 movimientos · 0 lotes/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Confirmar' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith(
      '/api/accounts/inv',
      expect.objectContaining({ method: 'PUT', body: JSON.stringify({ currency: 'EUR' }) }),
    ));
  });

  it('reconsulta currency-options tras convertir y muestra la reversión sin salir de la pestaña', async () => {
    let converted = false;
    const fetchMock = vi.fn(async (url: string, init?: RequestInit) => {
      if (String(url).includes('currency-options')) {
        return { ok: true, json: async () => converted ? {
          currency: 'MIXED', revertTo: 'EUR', blockedReason: null,
          byCurrency: {
            EUR: { movementCount: 3, holdingCount: 0, balance: 100 },
            USD: { movementCount: 0, holdingCount: 0, balance: 0 },
          },
        } : {
          currency: 'EUR', revertTo: null, blockedReason: null,
          byCurrency: {
            EUR: { movementCount: 3, holdingCount: 0, balance: 100 },
            USD: { movementCount: 0, holdingCount: 0, balance: 0 },
          },
        } };
      }
      if (init?.method === 'PUT') { converted = true; return { ok: true, json: async () => ({ ok: true, id: 'cash' }) }; }
      return { ok: true, json: async () => consolidatedKpi };
    });
    vi.stubGlobal('fetch', fetchMock);
    const utils = render(
      <ToastProvider>
        <SettingsPanel open accounts={accounts} selected={accounts[0]} onDataChanged={vi.fn()} onConverted={vi.fn()} onClose={vi.fn()} />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByRole('tab', { name: 'Cuenta' }));
    fireEvent.click(await screen.findByRole('button', { name: 'Convertir a mixta EUR/USD' }));
    fireEvent.click(screen.getByRole('button', { name: 'Confirmar' }));
    const mixed: AccountSummary = { id: 'cash', name: 'Cash demo', kind: 'CASH', currency: 'MIXED', balances: { EUR: 100, USD: 0 } };
    utils.rerender(
      <ToastProvider>
        <SettingsPanel open accounts={[mixed]} selected={mixed} onDataChanged={vi.fn()} onConverted={vi.fn()} onClose={vi.fn()} />
      </ToastProvider>,
    );
    expect(await screen.findByRole('button', { name: 'Revertir a EUR' })).toBeInTheDocument();
  });

  it('muestra error reintentable si currency-options falla y recupera al reintentar', async () => {
    let calls = 0;
    vi.stubGlobal('fetch', vi.fn(async (url: string) => {
      if (String(url).includes('currency-options')) {
        calls += 1;
        if (calls === 1) return { ok: false, json: async () => ({ error: 'fallo' }) };
        return { ok: true, json: async () => ({
          currency: 'EUR', revertTo: null, blockedReason: null,
          byCurrency: {
            EUR: { movementCount: 1, holdingCount: 0, balance: 10 },
            USD: { movementCount: 0, holdingCount: 0, balance: 0 },
          },
        }) };
      }
      return { ok: true, json: async () => consolidatedKpi };
    }));
    render(
      <ToastProvider>
        <SettingsPanel open accounts={accounts} selected={accounts[0]} onDataChanged={vi.fn()} onConverted={vi.fn()} onClose={vi.fn()} />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByRole('tab', { name: 'Cuenta' }));
    expect(await screen.findByText(/No se pudieron cargar las opciones de divisa/)).toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Convertir a mixta EUR/USD' })).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: 'Reintentar' }));
    await waitFor(() => expect(screen.getByRole('button', { name: 'Convertir a mixta EUR/USD' })).not.toBeDisabled());
  });

  it('no renderiza cuando está cerrado', () => {
    vi.stubGlobal('fetch', vi.fn());
    const { container } = render(
      <ToastProvider>
        <SettingsPanel open={false} accounts={accounts} selected={accounts[0]} onDataChanged={vi.fn()} onConverted={vi.fn()} onClose={vi.fn()} />
      </ToastProvider>,
    );
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument();
    expect(container.querySelector('.settings-panel')).not.toBeInTheDocument();
    expect(waitFor).toBeDefined();
  });
});
