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
