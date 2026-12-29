import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { Movement } from '../../api/types';
import { ToastProvider } from '../../components/ToastContext';
import { MovimientosSection } from './MovimientosSection';

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const eurRow: Movement = {
  Fecha: '2026-05-04 12:00:00', Tipo: 'Gasto', Concepto: 'Supermercado', Subconcepto: null,
  Total: 20, Saldo: 80, Moneda: 'EUR', _idx: 1, _etag: '"eur:1"',
};
const usdRow: Movement = {
  Fecha: '2026-05-05 12:00:00', Tipo: 'Ingreso', Concepto: 'Dividendo', Subconcepto: null,
  Total: 30, Saldo: 130, Moneda: 'USD', _idx: 3, _etag: '"usd:1"',
};
const usdPreciseRow: Movement = {
  Fecha: '2026-05-09 12:00:00', Tipo: 'Gasto', Concepto: 'Preciso USD', Subconcepto: null,
  Total: 18.451, Saldo: 121.55, Moneda: 'USD', _idx: 9, _etag: '"precise:1"',
};
const linkedRow: Movement = {
  ...usdRow, Fecha: '2026-05-06 12:00:00', Concepto: 'Transferencia entrante',
  Total: 10, Saldo: 140, _idx: 5, _etag: '"linked:1"', transferLinked: true,
};
const holdingRow: Movement = {
  Fecha: '2026-05-07 12:00:00', Tipo: 'Inversión', Concepto: 'Cartera · SYN #9',
  Subconcepto: null, Total: 100, Saldo: 140, Moneda: 'USD', _idx: 7, _etag: '"hold:1"', holdingManaged: true,
};
const syntheticRow: Movement = {
  Fecha: '2026-05-08 12:00:00', Tipo: 'Inversión', Concepto: 'Cartera',
  Subconcepto: null, Total: 50, Saldo: 140, Moneda: 'USD', _idx: null,
};

function renderJoint(fetchMock?: ReturnType<typeof vi.fn>) {
  const request = fetchMock ?? vi.fn().mockResolvedValue({ ok: true, json: async () => ({ ok: true, saldo: 140 }) });
  vi.stubGlobal('fetch', request);
  render(
    <ToastProvider>
      <MovimientosSection
        account="mixed" kind="CASH" currency="EUR" reportCurrency="EUR"
        data={[eurRow]} allData={[eurRow, usdRow, linkedRow, holdingRow, syntheticRow, usdPreciseRow]}
        visiblePanels={['add_movement']} onDataChanged={vi.fn()}
      />
    </ToastProvider>,
  );
  return request;
}

describe('vista conjunta de cuentas mixtas', () => {
  it('muestra ambas divisas cronológicamente con columna de divisa y saldos propios', () => {
    renderJoint();
    expect(screen.getByRole('button', { name: 'Todas' })).toHaveClass('active');
    const header = screen.getAllByRole('columnheader').map((th) => th.textContent);
    expect(header).toEqual(['Fecha', 'Tipo', 'Concepto', 'Subconcepto', 'Divisa', 'Importe', 'Saldo', '']);
    const rowTexts = screen.getAllByRole('row').slice(1).map((row) => row.textContent ?? '');
    expect(rowTexts.some((text) => text.includes('Cartera'))).toBe(true);
    const eurCell = within(screen.getByText('Supermercado').closest('tr')!).getAllByText('EUR');
    expect(eurCell).toHaveLength(1);
    const usdCell = within(screen.getByText('Dividendo').closest('tr')!).getAllByText('USD');
    expect(usdCell).toHaveLength(1);
    expect(rowTexts).toEqual(expect.arrayContaining([
      expect.stringContaining('30.00$'),
      expect.stringContaining('20.00€'),
      expect.stringContaining('130.00$'),
      expect.stringContaining('80.00€'),
    ]));
  });

  it('filtra por EUR y por USD sin mezclar importes', () => {
    renderJoint();
    fireEvent.click(screen.getByRole('button', { name: 'USD' }));
    expect(screen.getByText('Dividendo')).toBeInTheDocument();
    expect(screen.queryByText('Supermercado')).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'EUR' }));
    expect(screen.getByText('Supermercado')).toBeInTheDocument();
    expect(screen.queryByText('Dividendo')).not.toBeInTheDocument();
  });

  it('busca en ambas divisas desde Todas', () => {
    renderJoint();
    fireEvent.change(screen.getByLabelText('Concepto'), { target: { value: 'dividendo' } });
    expect(screen.getAllByText('Dividendo').some((el) => el.closest('tr') !== null)).toBe(true);
    expect(screen.queryByText('Supermercado')).not.toBeInTheDocument();
  });

  it('edita una fila USD con su _idx global y _etag desde la vista conjunta', async () => {
    const request = renderJoint();
    fireEvent.click(within(screen.getByText('Dividendo').closest('tr')!).getByRole('button', { name: 'Editar' }));
    const dialog = within(screen.getByRole('heading', { name: 'Editar movimiento' }).parentElement!);
    expect(dialog.getByPlaceholderText('0.00')).toHaveValue('30');
    expect(screen.getByText(/conserva el número tal cual, sin conversión/)).toBeInTheDocument();
    fireEvent.change(dialog.getByLabelText('Divisa'), { target: { value: 'EUR' } });
    fireEvent.click(dialog.getByRole('button', { name: 'Guardar cambios' }));
    await waitFor(() => expect(request).toHaveBeenCalledOnce());
    expect(request.mock.calls[0][0]).toBe('/api/movimiento/mixed');
    expect(request.mock.calls[0][1].headers['If-Match']).toBe('"usd:1"');
    expect(JSON.parse(request.mock.calls[0][1].body)).toEqual({ idx: 3, tipo: 'Ingreso', currency: 'EUR' });
  });

  it('borra una fila USD con su _idx global y confirma con su divisa', async () => {
    vi.stubGlobal('confirm', vi.fn(() => true));
    const request = renderJoint();
    const confirm = vi.mocked(window.confirm);
    fireEvent.click(within(screen.getByText('Dividendo').closest('tr')!).getByRole('button', { name: 'Borrar' }));
    expect(confirm).toHaveBeenCalledWith(expect.stringContaining('30,00$'));
    expect(confirm).toHaveBeenCalledWith(expect.stringContaining('Dividendo'));
    await waitFor(() => expect(request).toHaveBeenCalledOnce());
    expect(request.mock.calls[0][0]).toBe('/api/movimiento/mixed/3');
    expect(request.mock.calls[0][1].headers['If-Match']).toBe('"usd:1"');
    expect(request.mock.calls[0][1].method).toBe('DELETE');
  });

  it('duplica una fila USD conservando su moneda al guardar', async () => {
    const request = renderJoint();
    fireEvent.click(within(screen.getByText('Dividendo').closest('tr')!).getByRole('button', { name: 'Duplicar' }));
    await screen.findByDisplayValue('Dividendo');
    expect(screen.getByText(/Total \(USD\)/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Guardar' }));
    await waitFor(() => expect(request).toHaveBeenCalledOnce());
    const body = JSON.parse(request.mock.calls[0][1].body);
    expect(body).toEqual(expect.objectContaining({ tipo: 'Ingreso', concepto: 'Dividendo', currency: 'USD' }));
  });

  it('duplica conservando la precisión del importe y la moneda de origen', async () => {
    const request = renderJoint();
    fireEvent.click(within(screen.getByText('Preciso USD').closest('tr')!).getByRole('button', { name: 'Duplicar' }));
    await screen.findByDisplayValue('18.451');
    expect(screen.getByText(/Total \(USD\)/)).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Guardar' }));
    await waitFor(() => expect(request).toHaveBeenCalledOnce());
    expect(JSON.parse(request.mock.calls[0][1].body)).toEqual(expect.objectContaining({
      tipo: 'Gasto', concepto: 'Preciso USD', total: 18.451, currency: 'USD',
    }));
  });

  it('protege filas enlazadas, gestionadas por holdings y sintéticas', () => {
    renderJoint();
    const linked = screen.getAllByText('Transferencia entrante').find((el) => el.closest('tr') !== null)!.closest('tr')!;
    expect(within(linked).queryByRole('button', { name: 'Duplicar' })).not.toBeInTheDocument();
    const holding = screen.getByText('Cartera · SYN #9').closest('tr')!;
    expect(within(holding).queryByRole('button', { name: 'Editar' })).not.toBeInTheDocument();
    expect(within(holding).queryByRole('button', { name: 'Duplicar' })).not.toBeInTheDocument();
    expect(within(holding).queryByRole('button', { name: 'Borrar' })).not.toBeInTheDocument();
    const synthetic = screen.getAllByText('Cartera')[0].closest('tr')!;
    expect(within(synthetic).queryByRole('button', { name: 'Editar' })).not.toBeInTheDocument();
    expect(within(synthetic).queryByRole('button', { name: 'Borrar' })).not.toBeInTheDocument();
  });

  it('en cuentas fijas no muestra selector ni columna de divisa', () => {
    vi.stubGlobal('fetch', vi.fn());
    render(
      <ToastProvider>
        <MovimientosSection account="fixed" kind="CASH" currency="EUR" data={[eurRow]} visiblePanels={[]} onDataChanged={vi.fn()} />
      </ToastProvider>,
    );
    expect(screen.queryByRole('button', { name: 'Todas' })).not.toBeInTheDocument();
    expect(screen.queryByRole('columnheader', { name: 'Divisa' })).not.toBeInTheDocument();
  });
});
