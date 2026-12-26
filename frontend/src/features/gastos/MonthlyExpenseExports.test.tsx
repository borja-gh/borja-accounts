import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, expect, it, vi } from 'vitest';
import type { ExpenseExportStatus } from '../../api/types';
import { MonthlyExpenseExports } from './MonthlyExpenseExports';

afterEach(() => vi.unstubAllGlobals());

it('configura una carpeta y conserva meses pendientes e historial al reintentar un PDF', async () => {
  let status: ExpenseExportStatus = { folder: null, firstMonth: null, pending: [], history: [] };
  let fail = true;
  const fetch = vi.fn(async (_url: string, init?: RequestInit) => {
    if (init?.method === 'PUT') {
      status = {
        ...status,
        folder: JSON.parse(init.body as string).folder,
        firstMonth: '2026-10',
        pending: status.folder ? status.pending : ['2026-11', '2026-10'],
      };
    }
    if (init?.method === 'POST') {
      if (fail) {
        fail = false;
        return { ok: false, json: async () => ({ error: 'Ya existe un archivo con ese nombre' }) };
      }
      const { month, regenerate } = JSON.parse(init.body as string);
      if (regenerate) {
        const previous = status.history.find((item) => item.month === month);
        status = {
          ...status,
          history: [
            { month, version: (previous?.version ?? 0) + 1, path: `${status.folder}/${month}/resumen-cash-${month}-v2.pdf`, csvPath: `${status.folder}/${month}/extracto-cash-${month}-v2.csv`, exportedAt: '2026-12-02T10:00:00Z' },
            ...status.history,
          ],
        };
      } else {
        status = {
          ...status,
          pending: status.pending.filter((item) => item !== month),
          history: [{ month, version: 1, path: `${status.folder}/${month}/resumen-cash-${month}.pdf`, csvPath: `${status.folder}/${month}/extracto-cash-${month}.csv`, exportedAt: '2026-12-01T10:00:00Z' }],
        };
      }
    }
    return { ok: true, json: async () => status };
  });
  vi.stubGlobal('fetch', fetch);
  render(<MonthlyExpenseExports account="cash" />);
  const folder = await screen.findByLabelText('Carpeta local de destino');
  const save = screen.getByRole('button', { name: 'Guardar carpeta' });
  expect(save).toBeDisabled();
  fireEvent.change(folder, { target: { value: '/tmp/Exportes sintéticos' } });
  fireEvent.click(save);
  expect(await screen.findByText('2 meses pendientes')).toBeInTheDocument();

  const october = screen.getByRole('button', { name: 'Exportar PDF y CSV de oct 2026' });
  fireEvent.click(october);
  expect(await screen.findByRole('alert')).toHaveTextContent('Ya existe un archivo con ese nombre');
  expect(october).toBeEnabled();
  fireEvent.click(october);
  expect(await screen.findByText('1 mes pendiente')).toBeInTheDocument();
  expect(screen.queryByRole('button', { name: 'Exportar PDF y CSV de oct 2026' })).not.toBeInTheDocument();
  expect(screen.getByRole('button', { name: 'Exportar PDF y CSV de nov 2026' })).toBeEnabled();
  fireEvent.click(screen.getByText('Historial de exportaciones (1)'));
  expect(screen.getByText('/tmp/Exportes sintéticos/2026-10/resumen-cash-2026-10.pdf')).toBeVisible();
  expect(screen.getByText('/tmp/Exportes sintéticos/2026-10/extracto-cash-2026-10.csv')).toBeVisible();
  fireEvent.click(screen.getByRole('button', { name: 'Regenerar PDF y CSV de oct 2026 versión 1' }));
  expect(await screen.findByText('/tmp/Exportes sintéticos/2026-10/resumen-cash-2026-10-v2.pdf')).toBeVisible();
  expect(screen.getByText('/tmp/Exportes sintéticos/2026-10/extracto-cash-2026-10-v2.csv')).toBeVisible();
  expect(screen.getByText('oct 2026 · v1')).toBeVisible();
  fireEvent.change(folder, { target: { value: '/tmp/Otra' } });
  fireEvent.click(save);
  await waitFor(() => expect(save).toBeDisabled());
  expect(screen.getByText('/tmp/Exportes sintéticos/2026-10/resumen-cash-2026-10.pdf')).toBeVisible();
  expect(fetch).toHaveBeenCalledWith('/api/accounts/cash/expense-exports', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: '{"month":"2026-10"}',
  });
});
