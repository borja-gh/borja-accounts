import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import type { Movement } from '../../api/types';
import { ToastProvider } from '../../components/ToastContext';
import { MovimientosSection } from './MovimientosSection';
import { MovimientosTable } from './MovimientosTable';
import { searchedMovs, EMPTY_SEARCH } from './search';

afterEach(() => vi.unstubAllGlobals());

const outgoing: Movement = {
  Fecha: '2026-05-04 12:00:00', Tipo: 'Transferencia', Concepto: 'A BROKER', Subconcepto: null,
  Total: 100, Saldo: 900, _idx: 1, _etag: '"out:1"', transferLinked: true,
};
const incoming: Movement = {
  Fecha: '2026-05-04 12:00:00', Tipo: 'Ingreso', Concepto: 'Desde CASH', Subconcepto: null,
  Total: 100, Saldo: 100, _idx: 2, _etag: '"in:1"', transferLinked: true,
};
const unlinked: Movement = {
  Fecha: '2026-05-05 12:00:00', Tipo: 'Transferencia', Concepto: 'A cuenta externa', Subconcepto: null,
  Total: 40, Saldo: 860, _idx: 3, _etag: '"ext:1"',
};
const ordinaryIncome: Movement = {
  Fecha: '2026-05-06 12:00:00', Tipo: 'Ingreso', Concepto: 'Salario', Subconcepto: null,
  Total: 50, Saldo: 910, _idx: 4, _etag: '"ord:1"',
};

describe('nombres funcionales en la tabla y la búsqueda', () => {
  it('distingue saliente, entrante y Gasto sin reescribir datos', () => {
    render(<MovimientosTable rows={[outgoing, incoming, unlinked, ordinaryIncome]} kind="CASH" currency="EUR" onFilterByConcept={vi.fn()} onEdit={vi.fn()} onDelete={vi.fn()} />);
    expect(screen.getByText('Transferencia saliente')).toBeInTheDocument();
    expect(screen.getByText('Transferencia entrante')).toBeInTheDocument();
    expect(screen.getByText('Gasto')).toBeInTheDocument();
    expect(screen.getByText('Ingreso')).toBeInTheDocument();
    expect(screen.getByText('A cuenta externa')).toBeInTheDocument();
  });

  it('filtra patas enlazadas por dirección sin confundir ingresos ordinarios', () => {
    const rows = [outgoing, incoming, unlinked, ordinaryIncome];
    expect(searchedMovs(rows, { ...EMPTY_SEARCH, tipo: 'Transferencia_saliente' })).toEqual([outgoing]);
    expect(searchedMovs(rows, { ...EMPTY_SEARCH, tipo: 'Transferencia_entrante' })).toEqual([incoming]);
  });

  it('el alta CASH no ofrece Transferencia y duplica una salida sin vínculo como Gasto', async () => {
    const request = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ ok: true, saldo: 860 }) });
    vi.stubGlobal('fetch', request);
    render(
      <ToastProvider>
        <MovimientosSection account="cash" kind="CASH" currency="EUR" data={[unlinked]} visiblePanels={['add_movement']} onDataChanged={vi.fn()} />
      </ToastProvider>,
    );
    const typeSelect = [...document.querySelectorAll<HTMLElement>('.form-body select')].find((select) => 'options' in select && [...(select as HTMLSelectElement).options].some((option) => option.value === 'Gasto'))!;
    expect(within(typeSelect).queryByRole('option', { name: 'Transferencia' })).not.toBeInTheDocument();
    fireEvent.click(within(screen.getByText('A cuenta externa').closest('tr')!).getByRole('button', { name: 'Duplicar' }));
    await screen.findByDisplayValue('A cuenta externa');
    expect(typeSelect).toHaveValue('Gasto');
    fireEvent.click(screen.getByRole('button', { name: 'Guardar' }));
    await waitFor(() => expect(request).toHaveBeenCalledOnce());
    expect(JSON.parse(request.mock.calls[0][1].body)).toEqual(expect.objectContaining({
      tipo: 'Gasto', concepto: 'A cuenta externa', total: 40,
    }));
  });

  it('permite reclasificar una Transferencia CASH sin vínculo a Gasto en edición', async () => {
    const request = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ ok: true, saldo: 860 }) });
    vi.stubGlobal('fetch', request);
    render(
      <ToastProvider>
        <MovimientosSection account="cash" kind="CASH" currency="EUR" data={[unlinked]} visiblePanels={[]} onDataChanged={vi.fn()} />
      </ToastProvider>,
    );
    fireEvent.click(within(screen.getByText('A cuenta externa').closest('tr')!).getByRole('button', { name: 'Editar' }));
    const dialog = within(screen.getByRole('heading', { name: 'Editar movimiento' }).parentElement!);
    expect(dialog.getByText(/Se presenta como Gasto/)).toBeInTheDocument();
    fireEvent.change(dialog.getByLabelText('Tipo'), { target: { value: 'Gasto' } });
    fireEvent.click(dialog.getByRole('button', { name: 'Guardar cambios' }));
    await waitFor(() => expect(request).toHaveBeenCalledOnce());
    expect(JSON.parse(request.mock.calls[0][1].body)).toEqual({ idx: 3, tipo: 'Gasto' });
  });
});

describe('avisos de borrado y etiquetas de edición', () => {
  afterEach(() => {
    vi.unstubAllGlobals();
    vi.restoreAllMocks();
  });

  it('al borrar una salida sin enlace no avisa de dos patas y usa la etiqueta Gasto', async () => {
    vi.stubGlobal('confirm', vi.fn(() => true));
    const request = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ ok: true, saldo: 860 }) });
    vi.stubGlobal('fetch', request);
    render(
      <ToastProvider>
        <MovimientosSection account="cash" kind="CASH" currency="EUR" data={[unlinked]} visiblePanels={[]} onDataChanged={vi.fn()} />
      </ToastProvider>,
    );
    fireEvent.click(within(screen.getByText('A cuenta externa').closest('tr')!).getByRole('button', { name: 'Borrar' }));
    const message = vi.mocked(window.confirm).mock.calls[0][0] as string;
    expect(message).toContain('Gasto');
    expect(message).not.toContain('dos patas');
    await waitFor(() => expect(request).toHaveBeenCalledOnce());
  });

  it('al borrar una pata enlazada sí avisa de las dos patas', async () => {
    vi.stubGlobal('confirm', vi.fn(() => true));
    const request = vi.fn().mockResolvedValue({ ok: true, json: async () => ({ ok: true, saldo: 900 }) });
    vi.stubGlobal('fetch', request);
    render(
      <ToastProvider>
        <MovimientosSection account="cash" kind="CASH" currency="EUR" data={[outgoing]} visiblePanels={[]} onDataChanged={vi.fn()} />
      </ToastProvider>,
    );
    fireEvent.click(within(screen.getByText('A BROKER').closest('tr')!).getByRole('button', { name: 'Borrar' }));
    expect(vi.mocked(window.confirm).mock.calls[0][0] as string).toContain('dos patas');
    await waitFor(() => expect(request).toHaveBeenCalledOnce());
  });

  it('en edición una Liquidación de apuesta se muestra con su nombre funcional', () => {
    const row: Movement = {
      Fecha: '2026-05-06 12:00:00', Tipo: 'Apuestas_r', Concepto: 'B365', Subconcepto: '1',
      Total: 80, Saldo: 80, _idx: 9, _etag: '"bet:1"',
    };
    vi.stubGlobal('fetch', vi.fn());
    render(
      <ToastProvider>
        <MovimientosSection account="cash" kind="CASH" currency="EUR" data={[row]} visiblePanels={[]} onDataChanged={vi.fn()} />
      </ToastProvider>,
    );
    fireEvent.click(within(screen.getByText('B365').closest('tr')!).getByRole('button', { name: 'Editar' }));
    const dialog = within(screen.getByRole('heading', { name: 'Editar movimiento' }).parentElement!);
    expect(within(dialog.getByLabelText('Tipo')).getByRole('option', { selected: true })).toHaveTextContent('Liquidación de apuesta');
  });
});
