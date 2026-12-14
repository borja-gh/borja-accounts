import { fireEvent, render, screen, waitFor, within } from '@testing-library/react';
import { afterEach, describe, expect, it, vi } from 'vitest';
import { AgentTokensPanel } from './AgentTokensPanel';

const token = {
  id: 'synthetic-id', name: 'Synthetic agent', created_at: '2025-01-01T10:00:00Z',
  expires_at: '2099-01-01T10:00:00Z', revoked_at: null,
  grants: { cash: ['movements:read'] },
};
const accounts = [{ id: 'cash', name: 'Synthetic cash' }, { id: 'other', name: 'Synthetic other' }];

function reply(body: unknown, status = 200) {
  return { ok: status < 400, status, json: async () => body };
}

describe('AgentTokensPanel', () => {
  afterEach(() => vi.unstubAllGlobals());

  it('emite permisos explícitos y descarta el secreto al cerrar', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(reply({ tokens: [] }))
      .mockResolvedValueOnce(reply({ ...token, secret: 'ba_synthetic_once' }, 201))
      .mockResolvedValueOnce(reply({ tokens: [token] }));
    vi.stubGlobal('fetch', fetchMock);
    const copy = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal('navigator', { clipboard: { writeText: copy } });
    render(<AgentTokensPanel accounts={accounts} />);
    fireEvent.click(screen.getByRole('button', { name: /Acceso para agentes/ }));
    await screen.findByText('No hay tokens emitidos.');
    expect(screen.getByRole('button', { name: 'Emitir token' })).toBeDisabled();
    fireEvent.change(screen.getByLabelText('Nombre del agente'), { target: { value: 'Synthetic agent' } });
    fireEvent.click(within(screen.getByRole('group', { name: 'Synthetic cash' })).getByLabelText('Leer movimientos'));
    fireEvent.change(screen.getByLabelText('Caducidad'), { target: { value: '7' } });
    fireEvent.click(screen.getByRole('button', { name: 'Emitir token' }));
    await screen.findByText('ba_synthetic_once');
    const body = JSON.parse(fetchMock.mock.calls[1][1].body);
    expect(body.name).toBe('Synthetic agent');
    expect(body.grants).toEqual({ cash: ['movements:read'] });
    expect(new Date(body.expires_at).getTime() - Date.now()).toBeGreaterThan(6.9 * 86400000);
    fireEvent.click(screen.getByRole('button', { name: 'Copiar token' }));
    await waitFor(() => expect(copy).toHaveBeenCalledWith('ba_synthetic_once'));
    fireEvent.click(screen.getByRole('button', { name: 'Copiar OpenAPI' }));
    await waitFor(() => expect(copy).toHaveBeenCalledWith(`${window.location.origin}/api/v1/openapi.json`));
    fireEvent.click(screen.getByRole('button', { name: /Acceso para agentes/ }));
    fireEvent.click(screen.getByRole('button', { name: /Acceso para agentes/ }));
    await screen.findByRole('button', { name: 'Revocar Synthetic agent' });
    expect(screen.queryByText('ba_synthetic_once')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Copiar token' })).not.toBeInTheDocument();
  });

  it('revoca sin volver a recibir el secreto', async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(reply({ tokens: [token] })).mockResolvedValueOnce(reply(null, 204));
    vi.stubGlobal('fetch', fetchMock);
    render(<AgentTokensPanel accounts={accounts} />);
    fireEvent.click(screen.getByRole('button', { name: /Acceso para agentes/ }));
    fireEvent.click(await screen.findByRole('button', { name: 'Revocar Synthetic agent' }));
    await screen.findByText(/Token revocado/);
    expect(fetchMock).toHaveBeenLastCalledWith('/api/agent-tokens/synthetic-id/revoke', expect.objectContaining({ method: 'POST' }));
    expect(screen.queryByRole('button', { name: 'Revocar Synthetic agent' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Copiar token' })).not.toBeInTheDocument();
  });

  it('expone errores de carga y permite copiar la conexión sin secreto', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(reply({ error: { message: 'Origen inválido' } }, 403)));
    const copy = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal('navigator', { clipboard: { writeText: copy } });
    render(<AgentTokensPanel accounts={[]} />);
    fireEvent.click(screen.getByRole('button', { name: /Acceso para agentes/ }));
    expect(await screen.findByRole('alert')).toHaveTextContent('Origen inválido');
    fireEvent.click(screen.getByRole('button', { name: 'Copiar enlace de conexión' }));
    await waitFor(() => expect(copy).toHaveBeenCalledWith(`${window.location.origin}/api/v1`));
    expect(screen.getByRole('button', { name: 'Emitir token' })).toBeDisabled();
  });
});
