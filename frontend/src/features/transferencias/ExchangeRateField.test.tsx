import { act, fireEvent, render, screen } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ToastProvider } from '../../components/ToastContext';
import { ExchangeRateField } from './ExchangeRateField';

function renderField() {
  const onChange = vi.fn();
  render(
    <ToastProvider>
      <ExchangeRateField from="EUR" to="USD" value="" onChange={onChange} />
    </ToastProvider>,
  );
  return onChange;
}

function quoteResponse(base: string, quote: string, rate: number) {
  return new Response(JSON.stringify({ ok: true, base, quote, rate }));
}

function deferredResponse() {
  let resolve!: (response: Response) => void;
  const promise = new Promise<Response>((complete) => { resolve = complete; });
  return { promise, resolve };
}

describe('ExchangeRateField', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('consulta el tipo de cambio y rellena el input', async () => {
    const fetchMock = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({ ok: true, base: 'EUR', quote: 'USD', rate: 1.0875 }),
    });
    vi.stubGlobal('fetch', fetchMock);
    const onChange = renderField();

    fireEvent.click(screen.getByText('Consultar ahora'));
    await vi.waitFor(() => expect(onChange).toHaveBeenCalledWith('1.0875'));
    expect(fetchMock).toHaveBeenCalledWith('/api/fx?base=EUR&quote=USD');
    expect(await screen.findByText('Tipo EUR→USD: 1.0875')).toBeInTheDocument();
  });

  it('conserva la entrada manual si llega una cotización pendiente', async () => {
    const pending = deferredResponse();
    vi.stubGlobal('fetch', vi.fn().mockReturnValue(pending.promise));
    const onChange = vi.fn();
    const { rerender } = render(
      <ToastProvider>
        <ExchangeRateField from="EUR" to="USD" value="1.5" onChange={onChange} />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByText('Consultar ahora'));
    onChange.mockClear();
    rerender(
      <ToastProvider>
        <ExchangeRateField from="EUR" to="USD" value="2.0" onChange={onChange} />
      </ToastProvider>,
    );
    await act(async () => { pending.resolve(quoteResponse('EUR', 'USD', 1.25)); });
    expect(onChange).not.toHaveBeenCalled();
    expect(screen.queryByText('Tipo EUR→USD: 1.25')).not.toBeInTheDocument();
  });

  it('ignora la respuesta del par anterior aunque la nueva consulta siga pendiente', async () => {
    const previous = deferredResponse();
    const current = deferredResponse();
    const fetchMock = vi.fn().mockReturnValueOnce(previous.promise).mockReturnValueOnce(current.promise);
    vi.stubGlobal('fetch', fetchMock);
    const onChange = vi.fn();
    const { rerender } = render(
      <ToastProvider>
        <ExchangeRateField from="EUR" to="USD" value="" onChange={onChange} />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByText('Consultar ahora'));
    rerender(
      <ToastProvider>
        <ExchangeRateField from="USD" to="EUR" value="" onChange={onChange} />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByText('Consultar ahora'));

    await act(async () => { previous.resolve(quoteResponse('EUR', 'USD', 1.25)); });
    expect(onChange).not.toHaveBeenCalled();
    expect(screen.getByRole('button', { name: 'Consultando…' })).toBeDisabled();
    expect(screen.queryByText('Tipo EUR→USD: 1.25')).not.toBeInTheDocument();

    await act(async () => { current.resolve(quoteResponse('USD', 'EUR', 0.8)); });
    expect(onChange).toHaveBeenCalledExactlyOnceWith('0.8');
    expect(screen.getByText('Tipo USD→EUR: 0.8')).toBeInTheDocument();
  });

  it('ignora la respuesta de un campo reemplazado al cambiar el par', async () => {
    const previous = deferredResponse();
    vi.stubGlobal('fetch', vi.fn().mockReturnValue(previous.promise));
    const onChange = vi.fn();
    const { rerender } = render(
      <ToastProvider>
        <ExchangeRateField key="EUR-USD" from="EUR" to="USD" value="" onChange={onChange} />
      </ToastProvider>,
    );
    fireEvent.click(screen.getByText('Consultar ahora'));
    rerender(
      <ToastProvider>
        <ExchangeRateField key="USD-EUR" from="USD" to="EUR" value="" onChange={onChange} />
      </ToastProvider>,
    );

    await act(async () => { previous.resolve(quoteResponse('EUR', 'USD', 1.25)); });
    expect(onChange).not.toHaveBeenCalled();
    expect(screen.queryByText('Tipo EUR→USD: 1.25')).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Consultar ahora' })).toBeEnabled();
  });
});
