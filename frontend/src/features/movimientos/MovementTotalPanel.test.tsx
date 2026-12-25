import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, beforeEach, describe, expect, it, vi } from 'vitest';
import { MovementTotalPanel } from './MovementTotalPanel';

describe('MovementTotalPanel', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date(2026, 11, 1, 12));
  });
  afterEach(() => vi.useRealTimers());

  it('compensa gastos con devoluciones por concepto y fecha conservando el total propio de devoluciones', () => {
    const data = [
      { Fecha: '2026-09-05', Tipo: 'Gasto', Total: 100, Subconcepto: 'Cena' },
      { Fecha: '2026-10-05', Tipo: 'Devolución', Total: 60, Subconcepto: 'Cena' },
      { Fecha: '2026-10-10', Tipo: 'Gasto', Total: 5, Subconcepto: null },
    ].map((row, _idx) => ({ ...row, Concepto: 'Salida', Subconcepto: row.Subconcepto, Saldo: 0, _idx }));
    render(<MovementTotalPanel account="cash" kind="CASH" currency="EUR" data={data} />);
    expect(screen.getByLabelText(/Desde · Siempre/)).toHaveValue('');
    expect(screen.getByLabelText(/Hasta · Hoy/)).toHaveValue('2026-12-01');
    fireEvent.change(screen.getByPlaceholderText('Busca un concepto…'), { target: { value: 'Salida' } });
    expect(screen.getByText('45,00€')).toBeInTheDocument();
    expect(screen.getByText(/Total gastado neto en Salida · desde siempre hasta hoy/)).toBeInTheDocument();
    expect(screen.getByLabelText('Subconcepto')).toBeEnabled();
    fireEvent.change(screen.getByLabelText('Subconcepto'), { target: { value: screen.getByRole('option', { name: 'Cena' }).getAttribute('value') } });
    expect(screen.getByText('40,00€')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Subconcepto'), { target: { value: screen.getByRole('option', { name: 'Sin subconcepto' }).getAttribute('value') } });
    expect(screen.getByText('5,00€')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Subconcepto'), { target: { value: '' } });
    fireEvent.change(screen.getByLabelText(/Desde ·/), { target: { value: '2026-10-01' } });
    expect(screen.getByText('-55,00€')).toBeInTheDocument();
    expect(screen.getByText(/desde 1\/10\/2026 hasta hoy/)).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Tipo'), { target: { value: 'Devolución' } });
    expect(screen.getByText('60,00€')).toBeInTheDocument();
  });

  it('incluye la salida externa sin enlace en el total Gasto de CASH y excluye la enlazada', () => {
    const data = [
      { Fecha: '2026-10-05', Tipo: 'Gasto', Total: 100, Subconcepto: null },
      { Fecha: '2026-10-06', Tipo: 'Devolución', Total: 20, Subconcepto: null },
      { Fecha: '2026-10-07', Tipo: 'Transferencia', Total: 50, Subconcepto: null },
      { Fecha: '2026-10-08', Tipo: 'Transferencia', Total: 999, Subconcepto: null, transferLinked: true },
    ].map((row, _idx) => ({ ...row, Concepto: 'Salida', Saldo: 0, _idx }));
    render(<MovementTotalPanel account="cash" kind="CASH" currency="EUR" data={data} />);
    fireEvent.change(screen.getByPlaceholderText('Busca un concepto…'), { target: { value: 'Salida' } });
    expect(screen.getByText('130,00€')).toBeInTheDocument();
  });

  it('no incluye salidas externas en el total Gasto de INVESTMENT', () => {
    const data = [
      { Fecha: '2026-10-05', Tipo: 'Gasto', Total: 100, Subconcepto: null },
      { Fecha: '2026-10-07', Tipo: 'Transferencia', Total: 50, Subconcepto: null },
    ].map((row, _idx) => ({ ...row, Concepto: 'Salida', Saldo: 0, _idx }));
    render(<MovementTotalPanel account="inv" kind="INVESTMENT" currency="EUR" data={data} />);
    fireEvent.change(screen.getByPlaceholderText('Busca un concepto…'), { target: { value: 'Salida' } });
    expect(screen.getByText('100,00€')).toBeInTheDocument();
  });

  it('incluye todos los subconceptos por defecto y cambia el detalle para ingresos, nóminas y devoluciones', () => {
    const data = [
      { Tipo: 'Ingreso', Total: 8, Subconcepto: 'Sin subconcepto', Fecha: '2026-09-10' },
      { Tipo: 'Ingreso', Total: 10, Subconcepto: null, Fecha: '2026-10-10' },
      { Tipo: 'Ingreso', Total: 24, Subconcepto: 'Cliente', Fecha: '2026-11-15' },
      { Tipo: 'Nómina', Total: 100, Subconcepto: 'Cliente', Fecha: '2026-10-10' },
      { Tipo: 'Nómina', Total: 50, Subconcepto: null, Fecha: '2026-10-10' },
      { Tipo: 'Devolución', Total: 60, Subconcepto: 'Garantía', Fecha: '2026-10-10' },
      { Tipo: 'Ingreso', Total: 4, Subconcepto: 'Cliente', Fecha: '2026-10-10', Concepto: 'Otro' },
    ].map((row, _idx) => ({ Concepto: 'Coche', Saldo: 0, _idx, ...row }));
    render(<MovementTotalPanel account="cash" kind="CASH" currency="USD" data={data} />);
    const concept = screen.getByPlaceholderText('Busca un concepto…');
    const type = screen.getByLabelText('Tipo');
    const chooseSubconcept = (value: string | null) => fireEvent.change(screen.getByLabelText('Subconcepto'), {
      target: { value: JSON.stringify(value) },
    });

    fireEvent.click(concept);
    fireEvent.change(concept, { target: { value: 'Coc' } });
    fireEvent.mouseDown(screen.getByText('Coche'));
    expect(screen.getByText('-60,00$')).toBeInTheDocument();
    fireEvent.change(type, { target: { value: 'Ingreso' } });
    expect(screen.getByText('42,00$')).toBeInTheDocument();
    chooseSubconcept(null);
    expect(screen.getByText('10,00$')).toBeInTheDocument();
    chooseSubconcept('Sin subconcepto');
    expect(screen.getByText('8,00$')).toBeInTheDocument();
    chooseSubconcept('Cliente');
    fireEvent.change(screen.getByLabelText(/Hasta ·/), { target: { value: '2026-10-31' } });
    expect(screen.getByText('0,00$')).toBeInTheDocument();
    fireEvent.change(type, { target: { value: 'Nómina' } });
    expect(screen.getByLabelText('Subconcepto')).toHaveValue('');
    expect(screen.getByText('150,00$')).toBeInTheDocument();
    fireEvent.change(type, { target: { value: 'Ingreso' } });
    chooseSubconcept(null);
    fireEvent.change(concept, { target: { value: 'Otro' } });
    expect(screen.getByLabelText('Subconcepto')).toHaveValue('');
    expect(screen.getByText('4,00$')).toBeInTheDocument();
  });
});

describe('MovementTotalPanel con clasificación funcional', () => {
  beforeEach(() => {
    vi.useFakeTimers({ toFake: ['Date'] });
    vi.setSystemTime(new Date(2026, 11, 1, 12));
  });
  afterEach(() => vi.useRealTimers());

  it('el Gasto CASH suma la salida sin enlace y descuenta la Devolución exactamente una vez', () => {
    const data = [
      { Fecha: '2026-10-05', Tipo: 'Gasto', Total: 100, Subconcepto: null },
      { Fecha: '2026-10-06', Tipo: 'Devolución', Total: 20, Subconcepto: null },
      { Fecha: '2026-10-07', Tipo: 'Transferencia', Total: 50, Subconcepto: null },
      { Fecha: '2026-10-08', Tipo: 'Transferencia', Total: 999, Subconcepto: null, transferLinked: true },
    ].map((row, _idx) => ({ ...row, Concepto: 'Salida', Saldo: 0, _idx }));
    render(<MovementTotalPanel account="cash" kind="CASH" currency="EUR" data={data} />);
    fireEvent.change(screen.getByPlaceholderText('Busca un concepto…'), { target: { value: 'Salida' } });
    expect(screen.getByText('130,00€')).toBeInTheDocument();
  });

  it('el Ingreso excluye la pata entrante enlazada y la saliente tiene su propio total', () => {
    const data = [
      { Fecha: '2026-10-05', Tipo: 'Ingreso', Total: 100, Subconcepto: null },
      { Fecha: '2026-10-06', Tipo: 'Ingreso', Total: 30, Subconcepto: null, transferLinked: true },
      { Fecha: '2026-10-07', Tipo: 'Transferencia', Total: 30, Subconcepto: null, transferLinked: true },
    ].map((row, _idx) => ({ ...row, Concepto: 'Mismo', Saldo: 0, _idx }));
    render(<MovementTotalPanel account="cash" kind="CASH" currency="EUR" data={data} />);
    fireEvent.change(screen.getByLabelText('Tipo'), { target: { value: 'Ingreso' } });
    fireEvent.change(screen.getByPlaceholderText('Busca un concepto…'), { target: { value: 'Mismo' } });
    expect(screen.getByText('100,00€')).toBeInTheDocument();
    fireEvent.change(screen.getByLabelText('Tipo'), { target: { value: 'Transferencia_saliente' } });
    expect(screen.getByText('30,00€')).toBeInTheDocument();
  });

  it('en INVESTMENT el Gasto no incluye la Transferencia sin enlace', () => {
    const data = [
      { Fecha: '2026-10-05', Tipo: 'Gasto', Total: 100, Subconcepto: null },
      { Fecha: '2026-10-07', Tipo: 'Transferencia', Total: 50, Subconcepto: null },
    ].map((row, _idx) => ({ ...row, Concepto: 'Salida', Saldo: 0, _idx }));
    render(<MovementTotalPanel account="inv" kind="INVESTMENT" currency="EUR" data={data} />);
    fireEvent.change(screen.getByPlaceholderText('Busca un concepto…'), { target: { value: 'Salida' } });
    expect(screen.getByText('100,00€')).toBeInTheDocument();
  });
});
