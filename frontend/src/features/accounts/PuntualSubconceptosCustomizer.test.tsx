import { fireEvent, render, screen, waitFor } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { ToastProvider } from '../../components/ToastContext';
import { PuntualSubconceptosCustomizer } from './PuntualSubconceptosCustomizer';

const CATALOG = {
  subconceptos: [
    { concepto: 'Concierto', subconcepto: 'Casa Pepa', puntual: false },
    { concepto: 'Concierto', subconcepto: 'Salú', puntual: true },
    { concepto: 'Eventos', subconcepto: 'Puenting', puntual: false },
  ],
};

describe('PuntualSubconceptosCustomizer', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('carga el catálogo agrupado por concepto y guarda la selección', async () => {
    const fetchMock = vi.fn(async (_url: string, init?: { method?: string }) => {
      if (init?.method === 'PUT') return { ok: true, json: async () => ({ ok: true, puntualSubconceptos: [] }) };
      return { ok: true, json: async () => CATALOG };
    });
    vi.stubGlobal('fetch', fetchMock);
    const onSaved = vi.fn();
    render(
      <ToastProvider>
        <PuntualSubconceptosCustomizer accountId="cash1" onSaved={onSaved} />
      </ToastProvider>,
    );

    await waitFor(() => expect(screen.getByRole('checkbox', { name: 'Puntual: Concierto — Casa Pepa' })).toBeInTheDocument());
    expect(screen.getByRole('checkbox', { name: 'Puntual: Concierto — Salú' })).toBeChecked();
    expect(screen.getByText('Concierto')).toBeInTheDocument();
    expect(screen.getByText('Eventos')).toBeInTheDocument();

    fireEvent.click(screen.getByRole('checkbox', { name: 'Puntual: Concierto — Casa Pepa' }));
    fireEvent.click(screen.getByRole('checkbox', { name: 'Puntual: Eventos — Puenting' }));
    fireEvent.click(screen.getByRole('button', { name: 'Guardar' }));

    await waitFor(() => expect(fetchMock).toHaveBeenCalledWith('/api/accounts/cash1/puntual-subconceptos', expect.objectContaining({
      method: 'PUT',
      body: JSON.stringify({ subconceptos: [['Concierto', 'Casa Pepa'], ['Concierto', 'Salú'], ['Eventos', 'Puenting']] }),
    })));
    expect(onSaved).toHaveBeenCalledOnce();
  });

  it('avisa cuando la cuenta no tiene subconceptos', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => ({ ok: true, json: async () => ({ subconceptos: [] }) })));
    render(
      <ToastProvider>
        <PuntualSubconceptosCustomizer accountId="cash1" onSaved={() => {}} />
      </ToastProvider>,
    );
    await waitFor(() => expect(screen.getByText(/todavía no tiene subconceptos/)).toBeInTheDocument());
  });

  it('muestra error si la carga falla', async () => {
    vi.stubGlobal('fetch', vi.fn(async () => { throw new Error('network'); }));
    render(
      <ToastProvider>
        <PuntualSubconceptosCustomizer accountId="cash1" onSaved={() => {}} />
      </ToastProvider>,
    );
    await waitFor(() => expect(screen.getByText('No se pudieron cargar los subconceptos.')).toBeInTheDocument());
  });
});
