import { fireEvent, render, screen } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { submitTransfer } from '../../api/client';
import { ToastProvider } from '../../components/ToastContext';
import { TransferModal } from './TransferModal';

vi.mock('../../api/client', () => ({ submitTransfer: vi.fn(), fetchFxRate: vi.fn() }));

describe('TransferModal', () => {
  beforeEach(() => {
    vi.mocked(submitTransfer).mockResolvedValue({ ok: true, saldo_origen: 900, saldo_destino: 108.75 });
  });

  it.each([['.', '00'], [',', '23']])('acepta importes con %s y hora %s', async (separator, selectedHour) => {
    const { container } = render(
      <ToastProvider>
        <TransferModal
          open
          accounts={[
            { id: 'cash1', name: 'Cash', kind: 'CASH', currency: 'EUR', saldo: 1000 },
            { id: 'investment1', name: 'IBKR', kind: 'INVESTMENT', currency: 'USD', saldo: 0 },
          ]}
          onClose={vi.fn()}
          onSaved={vi.fn()}
        />
      </ToastProvider>,
    );
    fireEvent.change(screen.getByPlaceholderText('0.00'), { target: { value: `100${separator}25` } });
    fireEvent.change(screen.getByPlaceholderText('1.000000'), { target: { value: `1${separator}0875` } });
    fireEvent.change(container.querySelector('input[type="date"]')!, { target: { value: '2026-11-02' } });
    fireEvent.change(screen.getByRole('combobox', { name: 'Hora (24 horas)' }), { target: { value: selectedHour } });
    expect(container.querySelector('input[type="datetime-local"]')).not.toBeInTheDocument();
    expect(screen.getByText('100,25€ → 109,02$ (1 EUR = 1.0875 USD; se confirmará al pulsar Transferir)')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Transferir' }));
    await vi.waitFor(() => expect(submitTransfer).toHaveBeenCalledWith(expect.objectContaining({
      total: 100.25, exchangeRate: 1.0875, fecha: `2026-11-02T${selectedHour}:00`,
    })));
  });

  it('abre prellenada como transferencia interna con divisas opuestas y descarta el FX al cambiar el par', async () => {
    vi.mocked(submitTransfer).mockClear();
    render(
      <ToastProvider>
        <TransferModal open accounts={[
          { id: 'mixta', name: 'Mixta', kind: 'CASH', currency: 'MIXED', balances: { EUR: 50, USD: 0 } },
        ]} onClose={vi.fn()} onSaved={vi.fn()}
          initial={{ origen: 'mixta', destino: 'mixta', originCurrency: 'EUR', destinationCurrency: 'USD' }} />
      </ToastProvider>,
    );
    expect(screen.getByLabelText('Divisa de origen')).toHaveValue('EUR');
    expect(screen.getByLabelText('Divisa de destino')).toHaveValue('USD');
    fireEvent.change(screen.getByPlaceholderText('0.00'), { target: { value: '20' } });
    fireEvent.change(screen.getByPlaceholderText('1.000000'), { target: { value: '1.25' } });
    expect(screen.getByText('20,00€ → 25,00$ (1 EUR = 1.25 USD; se confirmará al pulsar Transferir)')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Divisa de destino'), { target: { value: 'EUR' } });
    expect(screen.queryByText(/20,00€ →/)).not.toBeInTheDocument();
    expect(screen.queryByPlaceholderText('1.000000')).not.toBeInTheDocument();
  });

  it('permite cambiar divisa dentro de una única cuenta mixta con FX confirmado', async () => {
    vi.mocked(submitTransfer).mockClear();
    render(
      <ToastProvider>
        <TransferModal open accounts={[
          { id: 'mixta', name: 'Mixta', kind: 'CASH', currency: 'MIXED', balances: { EUR: 50, USD: 0 } },
        ]} onClose={vi.fn()} onSaved={vi.fn()} />
      </ToastProvider>,
    );
    fireEvent.change(screen.getByPlaceholderText('0.00'), { target: { value: '20' } });
    fireEvent.click(screen.getByRole('button', { name: 'Transferir' }));
    expect(submitTransfer).not.toHaveBeenCalled();

    fireEvent.change(screen.getByLabelText('Divisa de origen'), { target: { value: 'EUR' } });
    fireEvent.change(screen.getByLabelText('Divisa de destino'), { target: { value: 'USD' } });
    fireEvent.change(screen.getByPlaceholderText('1.000000'), { target: { value: '1.25' } });
    expect(screen.getByText('20,00€ → 25,00$ (1 EUR = 1.25 USD; se confirmará al pulsar Transferir)')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Transferir' }));
    await vi.waitFor(() => expect(submitTransfer).toHaveBeenCalledWith(expect.objectContaining({
      origen: 'mixta', destino: 'mixta', originCurrency: 'EUR', destinationCurrency: 'USD', exchangeRate: 1.25,
    })));
  });
});
