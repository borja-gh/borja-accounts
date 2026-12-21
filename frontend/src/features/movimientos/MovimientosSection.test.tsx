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
