import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { RangeFilterBar } from './RangeFilterBar';
import type { Movement } from '../../api/types';

describe('RangeFilterBar', () => {
  afterEach(() => vi.useRealTimers());

  it('ofrece histórico, este mes y el mes pasado completo al cambiar de año', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(2027, 0, 1, 0, 30));
    const onChange = vi.fn();
    const { rerender } = render(
      <RangeFilterBar
        data={[]}
        filter={{ type: 'all' }}
        onChange={onChange}
        allLabel="Histórico"
        oneMonthLabel="Este mes"
        historicalAndRecentMonthsOnly
      />,
    );

    expect(screen.getAllByRole('button').map((button) => button.textContent)).toEqual(['Histórico', 'Este mes', 'Mes anterior', 'Elegir mes']);
    fireEvent.click(screen.getByRole('button', { name: 'Este mes' }));
    expect(onChange).toHaveBeenCalledWith({ type: '1m' });
    fireEvent.click(screen.getByRole('button', { name: 'Mes anterior' }));
    expect(onChange).toHaveBeenLastCalledWith({ type: 'custom', fromYm: '2026-12', toYm: '2026-12' });

    rerender(<RangeFilterBar data={[]} filter={{ type: 'custom', fromYm: '2026-12', toYm: '2026-12' }} onChange={onChange} historicalAndRecentMonthsOnly />);
    expect(screen.getByRole('button', { name: 'Mes anterior' })).toHaveClass('active');
    expect(screen.getByRole('button', { name: 'Mes' })).not.toHaveClass('active');
    expect(screen.getByRole('button', { name: 'Elegir mes' })).not.toHaveClass('active');
    fireEvent.click(screen.getByRole('button', { name: 'Elegir mes' }));
    expect(screen.getByRole('combobox', { name: 'Mes' })).toHaveValue('12');
    expect(screen.getByRole('combobox', { name: 'Año' })).toHaveValue('2026');
    fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }));
    fireEvent.click(screen.getByRole('button', { name: 'Todo' }));
    expect(onChange).toHaveBeenLastCalledWith({ type: 'all' });
  });

  it('permite años antiguos y huecos entre años sin aplicar mientras se edita', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(2027, 0, 1, 0, 30));
    const data = ['2010-03-01', '2026-12-31'].map((Fecha) => ({ Fecha } as Movement));
    const onChange = vi.fn();
    const { rerender } = render(<RangeFilterBar data={data} filter={{ type: 'all' }} onChange={onChange} historicalAndRecentMonthsOnly />);

    fireEvent.click(screen.getByRole('button', { name: 'Elegir mes' }));
    expect(screen.getByRole('combobox', { name: 'Año' }).querySelectorAll('option')).toHaveLength(19);
    fireEvent.change(screen.getByRole('combobox', { name: 'Mes' }), { target: { value: '06' } });
    fireEvent.change(screen.getByRole('combobox', { name: 'Año' }), { target: { value: '2014' } });
    expect(onChange).not.toHaveBeenCalled();
    fireEvent.click(screen.getByRole('button', { name: 'Aplicar' }));
    expect(onChange).toHaveBeenCalledExactlyOnceWith({ type: 'custom', fromYm: '2014-06', toYm: '2014-06' });
    rerender(<RangeFilterBar data={data} filter={{ type: 'custom', fromYm: '2014-06', toYm: '2014-06' }} onChange={onChange} historicalAndRecentMonthsOnly />);
    expect(screen.getByRole('button', { name: 'jun 2014' })).toHaveClass('active');

    fireEvent.click(screen.getByRole('button', { name: 'jun 2014' }));
    expect(screen.getByRole('combobox', { name: 'Mes' })).toHaveValue('06');
    expect(screen.getByRole('combobox', { name: 'Año' })).toHaveValue('2014');
    fireEvent.change(screen.getByRole('combobox', { name: 'Año' }), { target: { value: '2010' } });
    fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }));
    expect(onChange).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole('button', { name: 'jun 2014' }));
    expect(screen.getByRole('combobox', { name: 'Año' })).toHaveValue('2014');
    fireEvent.keyDown(document, { key: 'Escape' });
    expect(screen.queryByRole('combobox')).not.toBeInTheDocument();
    expect(onChange).toHaveBeenCalledTimes(1);
  });

  it('ofrece histórico, este año, año anterior y elegir año en agregado anual', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(2027, 0, 1, 0, 30));
    const data = ['2010-03-01', '2026-12-31'].map((Fecha) => ({ Fecha } as Movement));
    const onChange = vi.fn();
    const { rerender } = render(
      <RangeFilterBar
        data={data}
        filter={{ type: 'all' }}
        onChange={onChange}
        allLabel="Histórico"
        oneMonthLabel="Este mes"
        historicalAndRecentMonthsOnly
        aggregation="año"
      />,
    );

    expect(screen.getAllByRole('button').map((button) => button.textContent)).toEqual(['Histórico', 'Este año', 'Año anterior', 'Elegir año']);
    fireEvent.click(screen.getByRole('button', { name: 'Este año' }));
    expect(onChange).toHaveBeenCalledWith({ type: 'year', year: 2027 });
    fireEvent.click(screen.getByRole('button', { name: 'Año anterior' }));
    expect(onChange).toHaveBeenLastCalledWith({ type: 'year', year: 2026 });

    rerender(<RangeFilterBar data={data} filter={{ type: 'year', year: 2026 }} onChange={onChange} historicalAndRecentMonthsOnly aggregation="año" />);
    expect(screen.getByRole('button', { name: 'Año anterior' })).toHaveClass('active');
    expect(screen.getByRole('button', { name: 'Elegir año' })).not.toHaveClass('active');

    rerender(<RangeFilterBar data={data} filter={{ type: 'year', year: 2014 }} onChange={onChange} historicalAndRecentMonthsOnly aggregation="año" />);
    expect(screen.getByRole('button', { name: '2014' })).toHaveClass('active');
    fireEvent.click(screen.getByRole('button', { name: '2014' }));
    expect(screen.getByRole('combobox', { name: 'Año' })).toHaveValue('2014');
    expect(screen.getByRole('combobox', { name: 'Año' }).querySelectorAll('option')).toHaveLength(18);
    fireEvent.change(screen.getByRole('combobox', { name: 'Año' }), { target: { value: '2012' } });
    expect(onChange).toHaveBeenCalledTimes(2);
    fireEvent.click(screen.getByRole('button', { name: 'Aplicar' }));
    expect(onChange).toHaveBeenLastCalledWith({ type: 'year', year: 2012 });
  });

  it('mantiene el rango personalizado de dos meses en los otros paneles', () => {
    vi.useFakeTimers();
    vi.setSystemTime(new Date(2027, 0, 1));
    const onChange = vi.fn();
    render(<RangeFilterBar data={[]} filter={{ type: 'all' }} onChange={onChange} />);
    expect(screen.queryByRole('button', { name: 'Elegir mes' })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Personalizado' }));
    const months = screen.getAllByRole('combobox', { name: 'Mes' });
    const years = screen.getAllByRole('combobox', { name: 'Año' });
    fireEvent.change(years[0], { target: { value: '2026' } });
    fireEvent.change(months[0], { target: { value: '11' } });
    fireEvent.change(years[1], { target: { value: '2027' } });
    fireEvent.change(months[1], { target: { value: '02' } });
    fireEvent.click(screen.getByRole('button', { name: 'Aplicar' }));
    expect(onChange).toHaveBeenCalledExactlyOnceWith({ type: 'custom', fromYm: '2026-11', toYm: '2027-02' });
  });
});
