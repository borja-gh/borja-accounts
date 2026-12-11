import { fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { RangeFilterBar } from './RangeFilterBar';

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

    expect(screen.getAllByRole('button').map((button) => button.textContent)).toEqual(['Histórico', 'Este mes', 'Mes pasado']);
    fireEvent.click(screen.getByRole('button', { name: 'Este mes' }));
    expect(onChange).toHaveBeenCalledWith({ type: '1m' });
    fireEvent.click(screen.getByRole('button', { name: 'Mes pasado' }));
    expect(onChange).toHaveBeenLastCalledWith({ type: 'custom', fromYm: '2026-12', toYm: '2026-12' });

    rerender(<RangeFilterBar data={[]} filter={{ type: 'custom', fromYm: '2026-12', toYm: '2026-12' }} onChange={onChange} historicalAndRecentMonthsOnly />);
    expect(screen.getByRole('button', { name: 'Mes pasado' })).toHaveClass('active');
    expect(screen.getByRole('button', { name: 'Mes' })).not.toHaveClass('active');
    fireEvent.click(screen.getByRole('button', { name: 'Todo' }));
    expect(onChange).toHaveBeenLastCalledWith({ type: 'all' });
  });
});
