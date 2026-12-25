import { fireEvent, render, screen, within } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { backendFixture, expectedValues } from '../../test/goldenMaster';
import { extractVisibleText } from '../../test/extractVisibleText';
import { MovimientosTable } from './MovimientosTable';
import { EMPTY_SEARCH, searchedMovs } from './search';
import type { Movement } from '../../api/types';
import { fdt } from '../../lib/format';

const noop = () => {};

describe('MovimientosTable vacío', () => {
  it('indica que no hay movimientos visibles sin remitir a un panel que puede estar oculto', () => {
    render(<MovimientosTable rows={[]} currency="EUR" onFilterByConcept={noop} onEdit={noop} onDelete={noop} />);

    expect(screen.getByText(/Sin movimientos visibles/)).toBeInTheDocument();
    expect(screen.queryByText(/Añadir\s+movimiento/)).not.toBeInTheDocument();
  });
});

function addSubconceptColumn(values: string[]): string[] {
  const result = ['Fecha', 'Tipo', 'Concepto', 'Subconcepto', ...values.slice(3, 5)];
  let index = 5;
  while (index < values.length) {
    result.push(values[index], values[index + 1], values[index + 2], '—');
    index += 3;
    while (index < values.length && !/^\d{2}\/\d{2}\/\d{4}$/.test(values[index])) {
      result.push(values[index]);
      index += 1;
    }
  }
  return result;
}

function addDisplayedTimes(values: string[], rows: Movement[]): string[] {
  const labels = new Map(rows.map((row) => [fdt(row.Fecha).slice(0, 10), fdt(row.Fecha)]));
  return values.map((value) => labels.get(value) ?? value);
}

function addDeleteActions(values: string[]): string[] {
  return values.flatMap((value) => value === 'Editar' ? [value, 'Borrar'] : [value]);
}

// El vanilla (index.html) ordenaba los empates de misma Fecha por orden de
// inserción ascendente (sort estable sobre una clave que no incluye hora).
// searchedMovs() ahora rompe esos empates por _idx descendente -- el
// movimiento insertado más tarde ese día aparece arriba, coherente con
// "más reciente primero" -- así que dos filas del 05/07/2026 (Supermercado/
// Restaurante) se ven en orden invertido respecto al snapshot congelado.
function swapAdjacentRows(expected: string[], anchor: string, rowLen: number): string[] {
  const anchorIdx = expected.indexOf(anchor);
  const rowStart = anchorIdx - 2; // Fecha, Tipo, <anchor=Concepto>, ...
  const result = [...expected];
  const rowA = result.splice(rowStart, rowLen);
  const rowB = result.splice(rowStart, rowLen);
  result.splice(rowStart, 0, ...rowB, ...rowA);
  return result;
}

describe('MovimientosTable', () => {
  it('coincide con el golden master para cash1 salvo el reorden de empates de fecha', () => {
    const data: Movement[] = backendFixture.initial_data_cash1;
    const rows = searchedMovs(data, EMPTY_SEARCH);
    const { container } = render(
      <MovimientosTable rows={rows} currency="EUR" onFilterByConcept={noop} onDuplicate={noop} onEdit={noop} onDelete={noop} />,
    );
    const expected = swapAdjacentRows(expectedValues.cash1_movimientos_default, 'Supermercado', 7)
      .map((value) => (value === 'Apuestas' ? 'Apuesta' : value === 'Cobro apuesta' ? 'Liquidación de apuesta' : value));
    expect(extractVisibleText(container)).toEqual(addDeleteActions(addDisplayedTimes(addSubconceptColumn(expected), rows)));
  });

  it('coincide con el golden master para investment1', () => {
    const data: Movement[] = backendFixture.initial_data_investment1;
    const rows = searchedMovs(data, EMPTY_SEARCH);
    const { container } = render(
      <MovimientosTable rows={rows} currency="USD" onFilterByConcept={noop} onDuplicate={noop} onEdit={noop} onDelete={noop} />,
    );
    // Ya no es una transformación ligera del fixture congelado del vanilla:
    // build_investment_ledger (get_investment_kpis.py) ahora fusiona el
    // histórico con una fila "Inversión" por cartera de holdings ("Cartera
    // Prueba" aquí, ver tests/scenario.py), sin _idx real (no editable) y
    // sin signo (Inversión no mueve el saldo al abrir, ver ledger.py) --
    // esto desplaza todos los saldos posteriores respecto al vanilla.
    const expected = [
      'Fecha', 'Tipo', 'Concepto', 'Importe', 'Saldo',
      '02/07/2026', 'Ingreso', 'Dividendo', '+15.00$', '1355.00$', 'Duplicar', 'Editar',
      '25/06/2026', 'Ingreso', 'Desde OPENBANK', '+400.00$', '1340.00$', 'Duplicar', 'Editar',
      '08/06/2026', 'Liquidación de inversión', 'Cartera Bonos', '+150.00$', '940.00$', 'Duplicar', 'Editar',
      '01/06/2026', 'Liquidación de inversión', 'Cartera Prueba · MSFT #2', '+900.00$', '990.00$', 'Duplicar', 'Editar',
      '10/05/2026', 'Liquidación de inversión', 'Cartera Tech', '+400.00$', '1090.00$', 'Duplicar', 'Editar',
      '01/05/2026', 'Inversión', 'Cartera Prueba · MSFT #2', '1000.00$', '990.00$', 'Duplicar', 'Editar',
      '01/05/2026', 'Inversión', 'Cartera Prueba', '1000.00$', '990.00$',
      '12/04/2026', 'Inversión', 'Cartera Global', '250.00$', '990.00$', 'Duplicar', 'Editar',
      '01/03/2026', 'Gasto', 'Comisión custodia', '-10.00$', '990.00$', 'Duplicar', 'Editar',
      '05/02/2026', 'Inversión', 'Cartera Bonos', '200.00$', '1000.00$', 'Duplicar', 'Editar',
      '10/01/2026', 'Inversión', 'Cartera Tech', '300.00$', '1000.00$', 'Duplicar', 'Editar',
      '01/01/2026', 'Saldo Inicial', 'Apertura de cuenta', '+1000.00$', '1000.00$',
    ];
    expect(extractVisibleText(container)).toEqual(addDeleteActions(addDisplayedTimes(addSubconceptColumn(expected), rows)));
  });

  it('filtra movimientos por subconcepto sin distinguir mayúsculas', () => {
    const data: Movement[] = [
      { Fecha: '2026-01-01', Tipo: 'Ingreso', Concepto: 'Venta', Subconcepto: 'Colección', Total: 10, Saldo: 10, _idx: 0 },
      { Fecha: '2026-01-02', Tipo: 'Gasto', Concepto: 'Ocio', Subconcepto: 'Concierto', Total: 5, Saldo: 5, _idx: 1 },
    ];

    expect(searchedMovs(data, { ...EMPTY_SEARCH, subconcepto: 'COLECCIÓN' }).map((row) => row.Concepto))
      .toEqual(['Venta']);
  });

  it('ofrece borrar por fila para movimientos reales, preservando el saldo inicial y filas sintéticas', () => {
    const onDelete = vi.fn();
    const rows: Movement[] = [
      { Fecha: '2026-01-03', Tipo: 'Ingreso', Concepto: 'Venta', Subconcepto: null, Total: 10, Saldo: 110, _idx: 1 },
      { Fecha: '2026-01-02', Tipo: 'Ingreso', Concepto: 'Dividendo', Subconcepto: null, Total: 5, Saldo: 100, _idx: null },
      { Fecha: '2026-01-01', Tipo: 'Saldo Inicial', Concepto: 'Apertura', Subconcepto: null, Total: 100, Saldo: 100, _idx: 0 },
    ];
    render(<MovimientosTable rows={rows} currency="EUR" onFilterByConcept={noop} onEdit={noop} onDelete={onDelete} />);
    const row = screen.getByText('Venta').closest('tr')!;
    fireEvent.click(within(row).getByRole('button', { name: 'Borrar' }));
    expect(onDelete).toHaveBeenCalledWith(1);
    expect(screen.queryAllByRole('button', { name: 'Borrar' })).toHaveLength(1);
  });
});
