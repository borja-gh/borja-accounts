import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { beforeEach, describe, expect, it, vi } from 'vitest';
import { ToastProvider } from '../../components/ToastContext';
import { addMovement } from '../../api/client';
import { AddMovementForm } from './AddMovementForm';
import type { Movement } from '../../api/types';

vi.mock('../../api/client', () => ({ addMovement: vi.fn() }));

const eurGasto: Movement = {
  Fecha: '2026-05-04', Tipo: 'Gasto', Concepto: 'Luz', Subconcepto: null,
  Total: 30, Saldo: 70, Moneda: 'EUR', _idx: 1,
};
const usdGasto: Movement = {
  Fecha: '2026-05-05', Tipo: 'Gasto', Concepto: 'Luz USD', Subconcepto: null,
  Total: 18.451, Saldo: 90, Moneda: 'USD', _idx: 3,
};
const eurApuesta: Movement = {
  Fecha: '2026-05-03', Tipo: 'Apuestas', Concepto: 'B365', Subconcepto: '9',
  Total: 10, Saldo: 0, Moneda: 'EUR', _idx: 2,
};
const usdApuestas: Movement[] = [1, 2].map((n, i) => ({
  Fecha: `2026-05-0${i + 1}`, Tipo: 'Apuestas', Concepto: 'B365', Subconcepto: String(n),
  Total: 10, Saldo: 0, Moneda: 'USD' as const, _idx: 10 + i,
}));

function renderMixed() {
  render(
    <ToastProvider>
      <AddMovementForm
        account="mixed" kind="CASH" currency="EUR" reportCurrency="EUR"
        data={[eurGasto, eurApuesta]} allData={[eurGasto, usdGasto, eurApuesta, ...usdApuestas]}
        onSaved={vi.fn()}
      />
    </ToastProvider>,
  );
}

describe('alta mixta con divisa seleccionable', () => {
  beforeEach(() => {
    vi.mocked(addMovement).mockResolvedValue({ ok: true, saldo: 90, conceptoNuevo: false });
  });

  it('por defecto usa la divisa activa y sugiere solo conceptos de esa divisa', () => {
    renderMixed();
    expect(screen.getByLabelText('Divisa')).toHaveValue('EUR');
    fireEvent.focus(screen.getByPlaceholderText('Empieza a escribir…'));
    expect(screen.getByText('Luz')).toBeInTheDocument();
    expect(screen.queryByText('Luz USD')).not.toBeInTheDocument();
  });

  it('al cambiar a USD filtra conceptos y sugiere el siguiente subconcepto de apuestas de USD', () => {
    renderMixed();
    fireEvent.change(screen.getByLabelText('Divisa'), { target: { value: 'USD' } });
    fireEvent.focus(screen.getByPlaceholderText('Empieza a escribir…'));
    expect(screen.getByText('Luz USD')).toBeInTheDocument();
    expect(screen.queryByText('Luz')).not.toBeInTheDocument();
    fireEvent.change(screen.getByPlaceholderText('Empieza a escribir…'), { target: { value: 'B365' } });
    fireEvent.change(screen.getAllByRole('combobox')[1], { target: { value: 'Apuestas' } });
    fireEvent.focus(screen.getByPlaceholderText('Busca un subconcepto…'));
    expect(screen.getByText('3')).toBeInTheDocument();
    expect(screen.queryByText('10')).not.toBeInTheDocument();
  });

  it('guarda en la divisa elegida y vuelve a la activa', async () => {
    renderMixed();
    fireEvent.change(screen.getByLabelText('Divisa'), { target: { value: 'USD' } });
    fireEvent.change(screen.getByPlaceholderText('Empieza a escribir…'), { target: { value: 'Luz USD' } });
    fireEvent.change(screen.getByPlaceholderText('0.00'), { target: { value: '18.451' } });
    fireEvent.click(screen.getByRole('button', { name: 'Guardar' }));
    await waitFor(() => expect(addMovement).toHaveBeenCalledWith('mixed', expect.objectContaining({
      currency: 'USD', total: 18.451,
    })));
    expect(screen.getByLabelText('Divisa')).toHaveValue('EUR');
    expect(screen.getByText(/Total \(EUR\)/)).toBeInTheDocument();
  });

  it('en cuentas fijas no muestra selector de divisa', () => {
    render(
      <ToastProvider>
        <AddMovementForm account="fixed" kind="CASH" currency="EUR" data={[]} onSaved={vi.fn()} />
      </ToastProvider>,
    );
    expect(screen.queryByLabelText('Divisa')).not.toBeInTheDocument();
  });
});
