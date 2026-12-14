import { fireEvent, render, screen, waitFor } from '@testing-library/react';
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
  expect(JSON.parse(request.mock.calls[0][1].body)).toMatchObject({ idx: 0, concepto: 'Seleccionado' });
  expect(await screen.findByText('Recarga la página')).toBeInTheDocument();
});
