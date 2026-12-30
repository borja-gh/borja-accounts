import { useEffect, useRef, useState } from 'react';
import {
  connectionUrl, issueToken, listTokens, openApiUrl, permissions, revokeToken,
} from './client';
import type { AgentToken, IssuedToken, Permission } from './client';
import './agent-access.css';

const labels: Record<Permission, string> = {
  'movements:read': 'Leer movimientos',
  'movements:create': 'Añadir movimientos',
  'movements:update': 'Editar movimientos',
  'movements:delete': 'Borrar movimientos',
  'balances:read': 'Consultar saldo',
  'expenses:read': 'Consultar gastos',
  'budgets:read': 'Leer presupuestos',
  'budgets:write': 'Editar presupuestos',
  'budgets:delete': 'Borrar presupuestos',
  'transfers:read': 'Leer transferencias',
  'transfers:write': 'Gestionar transferencias',
  'transfers:delete': 'Borrar transferencias',
  'holdings:read': 'Leer carteras y lotes',
  'holdings:write': 'Gestionar carteras y lotes',
  'kpis:read': 'Consultar KPIs',
  'consolidated:read': 'Consultar consolidado',
  'monthly:read': 'Leer informe mensual',
};

interface Props {
  accounts: { id: string; name: string }[];
}

function tokenStatus(token: AgentToken): { label: string; className: string } {
  if (token.revoked_at) return { label: 'Revocado', className: 'is-revoked' };
  if (new Date(token.expires_at).getTime() <= Date.now()) return { label: 'Caducado', className: 'is-expired' };
  return { label: 'Activo', className: 'is-active' };
}

export function AgentTokensPanel({ accounts }: Props) {
  const [tokens, setTokens] = useState<AgentToken[]>([]);
  const [name, setName] = useState('');
  const [days, setDays] = useState(30);
  const [grants, setGrants] = useState<Record<string, Permission[]>>({});
  const [issued, setIssued] = useState<IssuedToken | null>(null);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [docsToken, setDocsToken] = useState('');
  const [docs, setDocs] = useState<{ paths?: Record<string, Record<string, { summary?: string }>> } | null>(null);
  const [docsError, setDocsError] = useState('');
  const [docsLoading, setDocsLoading] = useState(false);
  const docsRequest = useRef(0);
  const currentGrants = Object.fromEntries(Object.entries(grants).filter(
    ([id, values]) => values.length && accounts.some((account) => account.id === id),
  ));

  useEffect(() => {
    let active = true;
    setLoading(true);
    listTokens().then((items) => {
      if (active) { setTokens(items); setError(''); }
    }).catch((reason: Error) => {
      if (active) setError(reason.message);
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, []);

  function togglePermission(accountId: string, permission: Permission) {
    setGrants((current) => {
      const selected = current[accountId] || [];
      return { ...current, [accountId]: selected.includes(permission)
        ? selected.filter((item) => item !== permission) : [...selected, permission] };
    });
  }

  async function create() {
    setBusy(true); setError(''); setNotice(''); setIssued(null);
    try {
      const result = await issueToken(name.trim(), currentGrants, days);
      setIssued(result);
      const { secret: _secret, ...metadata } = result;
      setTokens((current) => [metadata, ...current]);
      setName(''); setGrants({});
    } catch (reason) {
      setError((reason as Error).message);
    } finally { setBusy(false); }
  }

  async function revoke(id: string) {
    setBusy(true); setError(''); setNotice('');
    try {
      await revokeToken(id);
      if (issued?.id === id) setIssued(null);
      docsRequest.current += 1;
      setDocs(null); setDocsError(''); setDocsToken(''); setDocsLoading(false);
      setTokens((current) => current.map((token) => token.id === id
        ? { ...token, revoked_at: new Date().toISOString() } : token));
      setNotice('Token revocado. Sus próximas peticiones serán rechazadas.');
    } catch (reason) {
      setError((reason as Error).message);
    } finally { setBusy(false); }
  }

  async function copy(value: string, message: string) {
    try {
      await navigator.clipboard.writeText(value);
      setNotice(message); setError('');
    } catch { setError('No se pudo copiar. Selecciona y copia el texto manualmente.'); }
  }

  async function loadDocs(secret: string) {
    const request = ++docsRequest.current;
    setDocsLoading(true); setDocsError(''); setDocs(null);
    try {
      const response = await fetch(openApiUrl, {
        headers: { Authorization: `Bearer ${secret}` }, cache: 'no-store',
      });
      if (request !== docsRequest.current) return;
      if (!response.ok) throw new Error('Token no válido o caducado.');
      const schema = await response.json();
      if (request === docsRequest.current) setDocs(schema);
    } catch (reason) {
      if (request === docsRequest.current) {
        setDocsError(reason instanceof Error ? reason.message : 'No se pudo cargar la documentación.');
      }
    } finally {
      if (request === docsRequest.current) setDocsLoading(false);
    }
  }

  return (
    <section className="agent-access">
      <div className="agent-access-content">
        <p className="agent-access-intro">Un agente solo accede a las cuentas y operaciones que autorices. Las altas y ediciones se ejecutan directamente y quedan auditadas localmente.</p>
        <div className="agent-access-connection">
          <div className="agent-access-connection-field">
            <span className="agent-access-field-label">Conexión</span>
            <code className="agent-access-connection-url">{connectionUrl}</code>
          </div>
          <div className="agent-access-actions">
            <button type="button" className="btn btn-ghost btn-compact" onClick={() => copy(connectionUrl, 'Enlace de conexión copiado.')}>Copiar enlace de conexión</button>
            <button type="button" className="btn btn-ghost btn-compact" onClick={() => copy(openApiUrl, 'Enlace OpenAPI copiado.')}>Copiar OpenAPI</button>
          </div>
          <p className="agent-access-hint">El token se envía en la cabecera <code>Authorization: Bearer</code>. Para un agente remoto, usa la URL HTTPS que muestra el launcher al activar Tailscale Funnel.</p>
          <form className="agent-access-docs" onSubmit={(event) => { event.preventDefault(); if (docsToken.trim()) void loadDocs(docsToken.trim()); setDocsToken(''); }}>
            <label><span className="agent-access-field-label">Documentación de la API</span>
              <input type="password" value={docsToken} autoComplete="off" placeholder="Token vigente"
                onChange={(event) => setDocsToken(event.target.value)} />
            </label>
            <button type="submit" className="btn btn-ghost btn-compact" disabled={docsLoading || !docsToken.trim()}>
              {docsLoading ? 'Cargando…' : 'Ver documentación con este token'}
            </button>
            {issued && <button type="button" className="btn btn-ghost btn-compact" disabled={docsLoading} onClick={() => void loadDocs(issued.secret)}>
              Ver con el token recién emitido
            </button>}
          </form>
          {docsError && <p role="alert" className="agent-access-alert is-error">{docsError}</p>}
          {docs && <div className="agent-access-docs-list">
            {Object.entries(docs.paths ?? {}).map(([path, methods]) => (
              <div key={path} className="agent-access-docs-operation">
                {Object.entries(methods).map(([method, operation]) => (
                  <p key={method}><strong>{method.toUpperCase()}</strong> <code>{path}</code>
                    {operation.summary && <> — {operation.summary}</>}
                  </p>
                ))}
              </div>
            ))}
            {!Object.keys(docs.paths ?? {}).length && <p className="agent-access-empty">Este token no concede operaciones.</p>}
          </div>}
        </div>
        {error && <p role="alert" className="agent-access-alert is-error">{error}</p>}
        {notice && <p role="status" className="agent-access-alert is-ok">{notice}</p>}
        {issued && <div className="agent-access-secret">
          <div className="agent-access-secret-copy">
            <strong>Guarda el token: solo se muestra en esta emisión.</strong>
            <p>Al cerrar este panel no podrás recuperarlo. Puedes revocarlo y emitir otro.</p>
          </div>
          <code className="agent-access-secret-value">{issued.secret}</code>
          <div className="agent-access-actions">
            <button type="button" className="btn btn-primary btn-compact" onClick={() => copy(issued.secret, 'Token copiado.')}>Copiar token</button>
            <button type="button" className="btn btn-ghost btn-compact" onClick={() => { setIssued(null); setNotice(''); }}>Ya lo he guardado</button>
          </div>
        </div>}
        <form className="agent-access-form" onSubmit={(event) => { event.preventDefault(); void create(); }}>
          <div className="agent-access-form-fields">
            <label className="settings-field"><span className="settings-field-label">Nombre del agente</span><input required maxLength={120} value={name} onChange={(event) => setName(event.target.value)} /></label>
            <label className="settings-field"><span className="settings-field-label">Caducidad</span><select value={days} onChange={(event) => setDays(Number(event.target.value))}>
              <option value={1}>1 día</option><option value={7}>7 días</option><option value={30}>30 días</option><option value={90}>90 días</option>
            </select></label>
          </div>
          <div className="agent-access-accounts">
            {accounts.map((account) => <fieldset key={account.id} disabled={busy} className="agent-access-account">
              <legend>{account.name}</legend>
              <div className="agent-access-permissions">
                {permissions.map((permission) => <label className="agent-access-permission" key={permission}>
                  <input type="checkbox" checked={currentGrants[account.id]?.includes(permission) || false}
                    onChange={() => togglePermission(account.id, permission)} />{labels[permission]}
                </label>)}
              </div>
            </fieldset>)}
            {!accounts.length && <p className="agent-access-no-accounts">Crea una cuenta para conceder acceso.</p>}
          </div>
          <div className="agent-access-form-footer">
            <button type="submit" className="btn btn-primary" disabled={busy || loading || !name.trim() || !Object.keys(currentGrants).length}>Emitir token</button>
          </div>
        </form>
        <div className="agent-access-tokens-head">
          <h3>Tokens emitidos</h3>
          {!!tokens.length && <span className="agent-access-count">{tokens.length}</span>}
        </div>
        {loading ? <p className="agent-access-loading" role="status">Cargando tokens…</p> : !tokens.length ? <p className="agent-access-empty">No hay tokens emitidos.</p> : <ul className="agent-access-tokens">
          {tokens.map((token) => {
            const status = tokenStatus(token);
            return <li key={token.id} className={`agent-access-token ${status.className}`}>
              <div className="agent-access-token-main">
                <strong>{token.name}</strong>
                <span className={`badge agent-access-status ${status.className}`}>{status.label}</span>
              </div>
              <span className="agent-access-token-expiry">
                Creado {new Date(token.created_at).toLocaleDateString()} · Caduca {new Date(token.expires_at).toLocaleString()}
              </span>
              {!token.revoked_at && <button type="button" className="btn btn-compact btn-ghost agent-access-revoke" disabled={busy} onClick={() => revoke(token.id)} aria-label={`Revocar ${token.name}`}>Revocar</button>}
              <div className="agent-access-token-grants">
                {Object.entries(token.grants).map(([id, values]) => <span className="agent-access-grant" key={id}>
                  {accounts.find((account) => account.id === id)?.name || id}: {values.map((p) => labels[p]).join(', ')}
                </span>)}
                {!Object.keys(token.grants).length && <span className="agent-access-grant is-empty">Sin cuentas concedidas</span>}
              </div>
            </li>;
          })}
        </ul>}
      </div>
    </section>
  );
}
