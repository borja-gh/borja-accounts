import { act, renderHook, waitFor } from '@testing-library/react';
import { describe, expect, it, vi } from 'vitest';
import { useRangeReport } from './useRangeReport';
import type { RangeFilter } from './RangeFilter';

function deferred<T>() {
  let resolve!: (value: T) => void;
  const promise = new Promise<T>((res) => { resolve = res; });
  return { promise, resolve };
}

describe('useRangeReport', () => {
  it('descarta respuestas obsoletas cuando las peticiones llegan fuera de orden', async () => {
    const first = deferred<{ id: string }>();
    const second = deferred<{ id: string }>();
    const fetcher = vi.fn()
      .mockReturnValueOnce(first.promise)
      .mockReturnValueOnce(second.promise);

    const { result, rerender } = renderHook(
      ({ filter }: { filter: RangeFilter }) => useRangeReport(fetcher, filter),
      { initialProps: { filter: { type: 'all' } as RangeFilter } },
    );
    rerender({ filter: { type: '1m' } });
    await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(2));

    // La respuesta de la petición nueva llega primero y la vieja después.
    act(() => { second.resolve({ id: 'nuevo' }); });
    await waitFor(() => expect(result.current.report).toEqual({ id: 'nuevo' }));
    act(() => { first.resolve({ id: 'viejo' }); });
    await waitFor(() => expect(fetcher).toHaveBeenCalledTimes(2));
    expect(result.current.report).toEqual({ id: 'nuevo' });
  });

  it('aplica el resultado de la última petición', async () => {
    const fetcher = vi.fn().mockResolvedValue({ id: 'ok' });
    const { result } = renderHook(
      ({ filter }: { filter: RangeFilter }) => useRangeReport(fetcher, filter),
      { initialProps: { filter: { type: 'all' as const } } },
    );
    await waitFor(() => expect(result.current.report).toEqual({ id: 'ok' }));
  });
});
