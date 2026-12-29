import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import type { Movement } from '../../api/types';
import { ToastProvider } from '../../components/ToastContext';
import { MovimientosSection } from './MovimientosSection';

afterEach(() => vi.unstubAllGlobals());

it('envía la identidad de la fila seleccionada aunque cambie el índice con el editor abierto', async () => {
  const selected: Movement = {
    Fecha: '2025-01-03 12:00:00', Tipo: 'Gasto', Concepto: 'Seleccionado', Subconcepto: null,
    Total: 10, Saldo: -10, _idx: 0, _etag: '"selected:1"',
  };
  const request = vi.fn().mockResolvedValue({ ok: false, json: async () => ({ error: 'Recarga la página' }) });
  vi.stubGlobal('fetch', request);
  const section = (data: Movement[]) => (
    <ToastProvider>
      <MovimientosSection account="cash" kind="CASH" currency="EUR" data={data} visiblePanels={[]} onDataChanged={vi.fn()} />
    </ToastProvider>
  );
  const { rerender } = render(section([selected]));
  fireEvent.click(screen.getByRole('button', { name: 'Editar' }));
  expect(screen.getByDisplayValue('Seleccionado')).toBeInTheDocument();

  rerender(section([
    { ...selected, Fecha: '2025-01-01 12:00:00', Concepto: 'Insertado', _etag: '"inserted:1"' },
    { ...selected, _idx: 1, _etag: '"selected:2"' },
  ]));
  fireEvent.click(screen.getByRole('button', { name: 'Guardar cambios' }));
  await waitFor(() => expect(request).toHaveBeenCalledWith('/api/movimiento/cash', expect.objectContaining({
    method: 'PUT', headers: { 'Content-Type': 'application/json', 'If-Match': '"selected:1"' },
  })));
  expect(JSON.parse(request.mock.calls[0][1].body)).toEqual({ idx: 0, tipo: 'Gasto' });
  expect(await screen.findByText('Recarga la página')).toBeInTheDocument();
});

it('reclasifica un ingreso como devolución y vuelve a cargar los paneles sin cambiar los demás campos', async () => {
  const row: Movement = {
    Fecha: '2026-05-04 12:37:49', Tipo: 'Ingreso', Concepto: 'Coche', Subconcepto: 'Seguro',
    Total: 18.451, Saldo: 18.45, _idx: 0, _etag: '"selected:1"',
  };
  const refresh = vi.fn();
  const request = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ saldo: 18.45 }) });
  vi.stubGlobal('fetch', request);
  render(
    <ToastProvider>
      <MovimientosSection account="cash" kind="CASH" currency="EUR" data={[row]} visiblePanels={[]} onDataChanged={refresh} />
    </ToastProvider>,
  );
  fireEvent.click(screen.getByRole('button', { name: 'Editar' }));
  const modal = within(screen.getByRole('heading', { name: 'Editar movimiento' }).parentElement!);
  const type = modal.getByLabelText('Tipo');
  expect(modal.queryByRole('option', { name: 'Transferencia' })).not.toBeInTheDocument();
  fireEvent.change(type, { target: { value: 'Devolución' } });
  expect(modal.getByDisplayValue('Coche')).toBeInTheDocument();
  expect(modal.getByDisplayValue('Seguro')).toBeInTheDocument();
  expect(modal.getByDisplayValue('18.451')).toBeInTheDocument();
  expect(modal.getByDisplayValue('2026-05-04')).toBeInTheDocument();
  fireEvent.click(modal.getByRole('button', { name: 'Guardar cambios' }));
  await waitFor(() => expect(refresh).toHaveBeenCalledOnce());
  expect(JSON.parse(request.mock.calls[0][1].body)).toEqual({ idx: 0, tipo: 'Devolución' });
});

it('ofrece reclasificar una Transferencia sin enlace como Gasto en CASH y mantiene la enlazada bloqueada', async () => {
  const external: Movement = {
    Fecha: '2026-05-04 12:37:49', Tipo: 'Transferencia', Concepto: 'Cuenta externa', Subconcepto: null,
    Total: 42.5, Saldo: -42.5, _idx: 0, _etag: '"external:1"',
  };
  const linked: Movement = {
    ...external, Concepto: 'A destino', _idx: 1, _etag: '"linked:1"', transferLinked: true,
  };
  const request = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ saldo: -42.5 }) });
  vi.stubGlobal('fetch', request);
  render(
    <ToastProvider>
      <MovimientosSection account="cash" kind="CASH" currency="EUR" data={[external, linked]} visiblePanels={[]} onDataChanged={vi.fn()} />
    </ToastProvider>,
  );
  const externalRow = screen.getByText('Cuenta externa').closest('tr')!;
  fireEvent.click(within(externalRow).getByRole('button', { name: 'Editar' }));
  const dialog = () => within(screen.getByRole('heading', { name: 'Editar movimiento' }).parentElement!);
  expect(within(dialog().getByLabelText('Tipo')).getAllByRole('option').map((option) => option.textContent)).toEqual(['Transferencia', 'Gasto']);
  fireEvent.change(dialog().getByLabelText('Tipo'), { target: { value: 'Gasto' } });
  fireEvent.click(dialog().getByRole('button', { name: 'Guardar cambios' }));
  await waitFor(() => expect(request).toHaveBeenCalledOnce());
  expect(JSON.parse(request.mock.calls[0][1].body)).toEqual({ idx: 0, tipo: 'Gasto' });

  const linkedRow = screen.getByText('A destino').closest('tr')!;
  fireEvent.click(within(linkedRow).getByRole('button', { name: 'Editar' }));
  expect(dialog().getByLabelText('Tipo')).toBeDisabled();
  expect(within(dialog().getByLabelText('Tipo')).getAllByRole('option').map((option) => option.textContent)).toEqual(['Transferencia saliente']);
});

it('envía tipo y divisa con el índice global de la fila mixta y mantiene la pata enlazada bloqueada', async () => {
  const row: Movement = {
    Fecha: '2026-05-04 12:37:49', Tipo: 'Ingreso', Concepto: 'Coche', Subconcepto: 'Seguro',
    Total: 18.451, Saldo: 18.45, Moneda: 'EUR', _idx: 4, _etag: '"selected:1"',
  };
  const linked: Movement = {
    ...row, Concepto: 'Desde USD', _idx: 8, _etag: '"linked:2"', transferLinked: true,
  };
  const request = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ saldo: 18.45 }) });
  vi.stubGlobal('fetch', request);
  render(
    <ToastProvider>
      <MovimientosSection account="cash" kind="CASH" currency="EUR" reportCurrency="EUR"
        data={[row, linked]} visiblePanels={['add_movement']} onDataChanged={vi.fn()} />
    </ToastProvider>,
  );
  const movementRow = screen.getByText('Coche').closest('tr')!;
  fireEvent.click(within(movementRow).getByRole('button', { name: 'Editar' }));
  const dialog = () => within(screen.getByRole('heading', { name: 'Editar movimiento' }).parentElement!);
  fireEvent.change(dialog().getByLabelText('Tipo'), { target: { value: 'Devolución' } });
  fireEvent.change(dialog().getByLabelText('Divisa'), { target: { value: 'USD' } });
  fireEvent.click(dialog().getByRole('button', { name: 'Guardar cambios' }));
  await waitFor(() => expect(screen.queryByRole('heading', { name: 'Editar movimiento' })).not.toBeInTheDocument());
  expect(request.mock.calls[0][1].headers['If-Match']).toBe('"selected:1"');
  expect(JSON.parse(request.mock.calls[0][1].body)).toEqual({ idx: 4, tipo: 'Devolución', currency: 'USD' });

  const transferRow = screen.getByText('Desde USD').closest('tr')!;
  expect(within(transferRow).queryByRole('button', { name: 'Duplicar' })).not.toBeInTheDocument();
  fireEvent.click(within(transferRow).getByRole('button', { name: 'Editar' }));
  expect(dialog().getByLabelText('Tipo')).toBeDisabled();
  expect(dialog().queryByLabelText('Divisa')).not.toBeInTheDocument();
  expect(dialog().getByPlaceholderText('0.00')).toHaveAttribute('readonly');
  fireEvent.change(dialog().getByPlaceholderText('Busca un subconcepto…'), { target: { value: 'Cambio' } });
  fireEvent.click(dialog().getByRole('button', { name: 'Guardar cambios' }));
  await waitFor(() => expect(request).toHaveBeenCalledTimes(2));
  expect(request.mock.calls[1][1].headers['If-Match']).toBe('"linked:2"');
  expect(JSON.parse(request.mock.calls[1][1].body)).toEqual({ idx: 8, tipo: 'Ingreso', subconcepto: 'Cambio' });
});
