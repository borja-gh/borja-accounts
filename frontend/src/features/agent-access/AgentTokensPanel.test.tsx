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

  it('emite permisos explícitos y oculta el secreto al confirmarlo', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(reply({ tokens: [] }))
      .mockResolvedValueOnce(reply({ ...token, secret: 'ba_synthetic_once' }, 201));
    vi.stubGlobal('fetch', fetchMock);
    const copy = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal('navigator', { clipboard: { writeText: copy } });
    render(<AgentTokensPanel accounts={accounts} />);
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
    await screen.findByRole('button', { name: 'Revocar Synthetic agent' });
    fireEvent.click(screen.getByRole('button', { name: 'Ya lo he guardado' }));
    expect(screen.queryByText('ba_synthetic_once')).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Copiar token' })).not.toBeInTheDocument();
  });

  it('consulta la documentación con Bearer sin poner el token en la URL ni guardarlo', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(reply({ tokens: [] }))
      .mockResolvedValueOnce(reply({ info: { version: '0.4.2' }, paths: { '/accounts': { get: { summary: 'Listar cuentas concedidas' } } } }));
    vi.stubGlobal('fetch', fetchMock);
    render(<AgentTokensPanel accounts={accounts} />);
    await screen.findByText('No hay tokens emitidos.');
    const input = screen.getByPlaceholderText('Token vigente');
    fireEvent.change(input, { target: { value: 'ba_synthetic_docs' } });
    fireEvent.click(screen.getByRole('button', { name: 'Ver documentación con este token' }));
    expect(await screen.findByText(/GET/)).toBeInTheDocument();
    expect(screen.getByText('/accounts')).toBeInTheDocument();
    expect(fetchMock).toHaveBeenLastCalledWith(`${window.location.origin}/api/v1/openapi.json`,
      expect.objectContaining({ headers: { Authorization: 'Bearer ba_synthetic_docs' }, cache: 'no-store' }));
    expect(input).toHaveValue('');
    expect(window.localStorage.getItem('ba_synthetic_docs')).toBeNull();
  });

  it('limpia la documentación mostrada al revocar', async () => {
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(reply({ tokens: [token] }))
      .mockResolvedValueOnce(reply({ paths: { '/accounts': { get: { summary: 'Listar cuentas concedidas' } } } }))
      .mockResolvedValueOnce(reply(null, 204));
    vi.stubGlobal('fetch', fetchMock);
    render(<AgentTokensPanel accounts={accounts} />);
    await screen.findByRole('button', { name: 'Revocar Synthetic agent' });
    const input = screen.getByPlaceholderText('Token vigente');
    fireEvent.change(input, { target: { value: 'ba_synthetic_docs' } });
    fireEvent.click(screen.getByRole('button', { name: 'Ver documentación con este token' }));
    expect(await screen.findByText('/accounts')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Revocar Synthetic agent' }));
    await screen.findByText(/Token revocado/);
    expect(screen.queryByText('/accounts')).not.toBeInTheDocument();
  });

  it('no repopula la documentación de una consulta en vuelo tras revocar', async () => {
    let resolveDocs: (value: unknown) => void = () => undefined;
    const docsResponse = new Promise((resolve) => { resolveDocs = resolve; });
    const fetchMock = vi.fn()
      .mockResolvedValueOnce(reply({ tokens: [token] }))
      .mockImplementationOnce(() => docsResponse)
      .mockResolvedValueOnce(reply(null, 204))
      .mockResolvedValueOnce(reply({ paths: { '/accounts/{account_id}/balance': { get: { summary: 'Consultar el saldo de una cuenta' } } } }));
    vi.stubGlobal('fetch', fetchMock);
    render(<AgentTokensPanel accounts={accounts} />);
    await screen.findByRole('button', { name: 'Revocar Synthetic agent' });
    const input = screen.getByPlaceholderText('Token vigente');
    fireEvent.change(input, { target: { value: 'ba_synthetic_docs' } });
    fireEvent.click(screen.getByRole('button', { name: 'Ver documentación con este token' }));
    expect(screen.getByText('Cargando…')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Revocar Synthetic agent' }));
    await screen.findByText(/Token revocado/);
    expect(screen.queryByText('Cargando…')).not.toBeInTheDocument();
    fireEvent.change(input, { target: { value: 'ba_synthetic_second' } });
    expect(screen.getByRole('button', { name: 'Ver documentación con este token' })).not.toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: 'Ver documentación con este token' }));
    expect(await screen.findByText('/accounts/{account_id}/balance')).toBeInTheDocument();
    resolveDocs(reply({ paths: { '/accounts': { get: { summary: 'Listar cuentas concedidas' } } } }));
    await waitFor(() => {
      expect(screen.getByText('/accounts/{account_id}/balance')).toBeInTheDocument();
      expect(screen.queryByText('/accounts')).not.toBeInTheDocument();
    });
  });

  it('revoca sin volver a recibir el secreto', async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(reply({ tokens: [token] })).mockResolvedValueOnce(reply(null, 204));
    vi.stubGlobal('fetch', fetchMock);
    render(<AgentTokensPanel accounts={accounts} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Revocar Synthetic agent' }));
    await screen.findByText(/Token revocado/);
    expect(fetchMock).toHaveBeenLastCalledWith('/api/agent-tokens/synthetic-id/revoke', expect.objectContaining({ method: 'POST' }));
    expect(screen.queryByRole('button', { name: 'Revocar Synthetic agent' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: 'Copiar token' })).not.toBeInTheDocument();
  });

  it('oculta revocados en historial plegado, quita de la vista y persiste', async () => {
    const revoked = { ...token, id: 'revoked-id', name: 'Old agent', revoked_at: '2025-02-01T10:00:00Z' };
    const fetchMock = vi.fn().mockResolvedValue(reply({ tokens: [token, revoked] }));
    vi.stubGlobal('fetch', fetchMock);
    render(<AgentTokensPanel accounts={accounts} />);
    const history = await screen.findByText('Historial de revocados (1)');
    expect(history.closest('details')).not.toHaveAttribute('open');
    expect(screen.getByText('Old agent')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Quitar de la vista' }));
    expect(screen.queryByText('Old agent')).not.toBeInTheDocument();
    expect(screen.getByText('Historial de revocados (0)')).toBeInTheDocument();
    expect(JSON.parse(window.localStorage.getItem('borja-accounts:agent-tokens:hidden-revoked') || '[]')).toEqual(['revoked-id']);
    fireEvent.click(screen.getByRole('button', { name: 'Mostrar revocados ocultos' }));
    expect(screen.getByText('Old agent')).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Limpiar todos los revocados' }));
    expect(screen.queryByText('Old agent')).not.toBeInTheDocument();
    expect(screen.getByText('Synthetic agent')).toBeInTheDocument();
  });

  it('edita permisos precargados y cancela sin enviar', async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(reply({ tokens: [token] }))
      .mockResolvedValueOnce(reply({ ...token, grants: { cash: ['movements:read', 'balances:read'] } }));
    vi.stubGlobal('fetch', fetchMock);
    render(<AgentTokensPanel accounts={accounts} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Editar permisos' }));
    expect(screen.getByRole('button', { name: 'Guardar permisos' })).toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }));
    expect(fetchMock).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole('button', { name: 'Editar permisos' }));
    fireEvent.click(within(screen.getAllByRole('group', { name: 'Synthetic cash' }).at(-1)!).getByLabelText('Consultar saldo'));
    fireEvent.click(screen.getByRole('button', { name: 'Guardar permisos' }));
    await waitFor(() => expect(fetchMock).toHaveBeenCalledTimes(2));
    expect(fetchMock.mock.calls[1][0]).toBe('/api/agent-tokens/synthetic-id');
    expect(fetchMock.mock.calls[1][1]).toMatchObject({ method: 'PUT' });
    expect(JSON.parse(fetchMock.mock.calls[1][1].body).grants).toEqual({ cash: ['movements:read', 'balances:read'] });
    await screen.findByText(/Permisos actualizados/);
    expect(screen.getAllByText('Consultar saldo').length).toBeGreaterThanOrEqual(1);
  });

  it('rota el secreto solo tras confirmar y lo muestra una vez', async () => {
    const copy = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal('navigator', { clipboard: { writeText: copy } });
    const fetchMock = vi.fn().mockResolvedValueOnce(reply({ tokens: [token] }))
      .mockResolvedValueOnce(reply({ ...token, secret: 'ba_rotated_once' }));
    vi.stubGlobal('fetch', fetchMock);
    render(<AgentTokensPanel accounts={accounts} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Rotar secreto de Synthetic agent' }));
    expect(screen.getByText(/invalidará inmediatamente el actual/)).toBeInTheDocument();
    expect(fetchMock).toHaveBeenCalledTimes(1);
    fireEvent.click(screen.getByRole('button', { name: 'Confirmar rotación' }));
    await screen.findByText('ba_rotated_once');
    expect(fetchMock.mock.calls[1][0]).toBe('/api/agent-tokens/synthetic-id/rotate');
    fireEvent.click(screen.getByRole('button', { name: 'Copiar nuevo secreto' }));
    await waitFor(() => expect(copy).toHaveBeenCalledWith('ba_rotated_once'));
    expect(screen.getByText('ba_rotated_once').closest('li')).toHaveTextContent('Synthetic agent');
    expect(screen.queryByRole('button', { name: 'Copiar token' })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Ocultar secreto' }));
    expect(screen.queryByText('ba_rotated_once')).not.toBeInTheDocument();
    expect(window.localStorage.getItem('ba_rotated_once')).toBeNull();
  });


  it('muestra el secreto rotado junto a su token y hace scroll a él', async () => {
    const scroll = vi.fn();
    Object.defineProperty(HTMLElement.prototype, 'scrollIntoView', { value: scroll, configurable: true });
    const fetchMock = vi.fn().mockResolvedValueOnce(reply({ tokens: [token] }))
      .mockResolvedValueOnce(reply({ ...token, secret: 'ba_rotated_near' }));
    vi.stubGlobal('fetch', fetchMock);
    render(<AgentTokensPanel accounts={accounts} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Rotar secreto de Synthetic agent' }));
    fireEvent.click(screen.getByRole('button', { name: 'Confirmar rotación' }));
    await screen.findByText('ba_rotated_near');
    expect(scroll).toHaveBeenCalledWith({ block: 'nearest' });
    expect(screen.getByText('ba_rotated_near').closest('li')).toHaveTextContent('Synthetic agent');
    expect(screen.getByRole('button', { name: 'Copiar nuevo secreto' })).toBeInTheDocument();
  });

  it('no abre editor y confirmación de rotación a la vez y conserva la cancelación', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(reply({ tokens: [token] })));
    render(<AgentTokensPanel accounts={accounts} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Editar permisos' }));
    expect(screen.getByRole('button', { name: /Rotar secreto/ })).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }));
    expect(screen.queryByRole('button', { name: 'Guardar permisos' })).not.toBeInTheDocument();
    fireEvent.click(screen.getByRole('button', { name: 'Rotar secreto de Synthetic agent' }));
    expect(screen.getByRole('button', { name: 'Editar permisos' })).toBeDisabled();
    fireEvent.click(screen.getByRole('button', { name: 'Cancelar' }));
    expect(screen.queryByRole('button', { name: 'Confirmar rotación' })).not.toBeInTheDocument();
  });

  it('muestra errores de guardar junto a la fila y mantiene el editor abierto', async () => {
    const fetchMock = vi.fn().mockResolvedValueOnce(reply({ tokens: [token] }))
      .mockResolvedValueOnce(reply({ error: { message: 'Permiso no válido' } }, 422));
    vi.stubGlobal('fetch', fetchMock);
    render(<AgentTokensPanel accounts={accounts} />);
    fireEvent.click(await screen.findByRole('button', { name: 'Editar permisos' }));
    fireEvent.click(screen.getByRole('button', { name: 'Guardar permisos' }));
    const alert = await screen.findByRole('alert');
    expect(alert).toHaveTextContent('Permiso no válido');
    expect(alert.closest('li')).toHaveTextContent('Synthetic agent');
    expect(screen.getByRole('button', { name: 'Guardar permisos' })).toBeInTheDocument();
  });

  it('no ofrece editar ni rotar caducados', async () => {
    const expired = { ...token, expires_at: '2020-01-01T10:00:00Z' };
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(reply({ tokens: [expired] })));
    render(<AgentTokensPanel accounts={accounts} />);
    await screen.findByText('Caducado');
    expect(screen.queryByRole('button', { name: 'Editar permisos' })).not.toBeInTheDocument();
    expect(screen.queryByRole('button', { name: /Rotar secreto/ })).not.toBeInTheDocument();
    expect(screen.getByRole('button', { name: 'Revocar Synthetic agent' })).toBeInTheDocument();
  });

  it('expone errores de carga y permite copiar la conexión sin secreto', async () => {
    vi.stubGlobal('fetch', vi.fn().mockResolvedValue(reply({ error: { message: 'Origen inválido' } }, 403)));
    const copy = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal('navigator', { clipboard: { writeText: copy } });
    render(<AgentTokensPanel accounts={[]} />);
    expect(await screen.findByRole('alert')).toHaveTextContent('Origen inválido');
    fireEvent.click(screen.getByRole('button', { name: 'Copiar enlace de conexión' }));
    await waitFor(() => expect(copy).toHaveBeenCalledWith(`${window.location.origin}/api/v1`));
    expect(screen.getByRole('button', { name: 'Emitir token' })).toBeDisabled();
  });
});
