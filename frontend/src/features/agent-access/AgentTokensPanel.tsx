import { useEffect, useId, useState } from 'react';
import {
  connectionUrl, documentationUrl, issueToken, listTokens, permissions, revokeToken,
} from './client';
import type { AgentToken, IssuedToken, Permission } from './client';
import './agent-access.css';

const labels: Record<Permission, string> = {
  'movements:read': 'Leer movimientos',
  'movements:create': 'Añadir movimientos',
  'movements:update': 'Editar movimientos',
  'balances:read': 'Consultar saldo',
  'expenses:read': 'Consultar gastos',
};

interface Props {
  accounts: { id: string; name: string }[];
}

export function AgentTokensPanel({ accounts }: Props) {
  const [expanded, setExpanded] = useState(false);
  const [tokens, setTokens] = useState<AgentToken[]>([]);
  const [name, setName] = useState('');
  const [days, setDays] = useState(30);
  const [grants, setGrants] = useState<Record<string, Permission[]>>({});
  const [issued, setIssued] = useState<IssuedToken | null>(null);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const contentId = useId();
  const currentGrants = Object.fromEntries(Object.entries(grants).filter(
    ([id, values]) => values.length && accounts.some((account) => account.id === id),
  ));

  useEffect(() => {
    if (!expanded) return;
    let active = true;
    setLoading(true);
    listTokens().then((items) => {
      if (active) { setTokens(items); setError(''); }
    }).catch((reason: Error) => {
      if (active) setError(reason.message);
    }).finally(() => { if (active) setLoading(false); });
    return () => { active = false; };
  }, [expanded]);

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

  return (
    <section className="agent-access">
      <button type="button" className="agent-access-toggle" aria-expanded={expanded} aria-controls={contentId}
        onClick={() => { setExpanded(!expanded); setIssued(null); setNotice(''); }}>
        <strong>Acceso para agentes</strong><span>Tokens y permisos por cuenta</span>
      </button>
      {expanded && <div id={contentId} className="agent-access-content">
        <p>Un agente solo accede a las cuentas y operaciones que autorices. Las altas y ediciones se ejecutan directamente y quedan auditadas localmente.</p>
        <p>Conexión: <code>{connectionUrl}</code>. El token se envía en la cabecera <code>Authorization: Bearer</code>.</p>
        <div className="agent-access-actions">
          <button type="button" onClick={() => copy(connectionUrl, 'Enlace de conexión copiado.')}>Copiar enlace de conexión</button>
          <a href={documentationUrl} target="_blank" rel="noreferrer">Documentación de la API</a>
          <button type="button" onClick={() => copy(documentationUrl, 'Enlace de documentación copiado.')}>Copiar documentación</button>
        </div>
        <p>Para acceso remoto, configura un túnel o proxy hacia el puerto 8002. Comparte únicamente la integración; la gestión local permanece en el 8001.</p>
        {error && <p role="alert">{error}</p>}
        {notice && <p role="status">{notice}</p>}
        {issued && <div className="agent-access-secret">
          <strong>Guarda el token: solo se muestra en esta emisión.</strong>
          <p>Al cerrar este panel no podrás recuperarlo. Puedes revocarlo y emitir otro.</p>
          <code>{issued.secret}</code>
          <div className="agent-access-actions">
            <button type="button" onClick={() => copy(issued.secret, 'Token copiado.')}>Copiar token</button>
            <button type="button" onClick={() => { setIssued(null); setNotice(''); }}>Ya lo he guardado</button>
          </div>
        </div>}
        <form onSubmit={(event) => { event.preventDefault(); void create(); }}>
          <label>Nombre del agente<input required maxLength={120} value={name} onChange={(event) => setName(event.target.value)} /></label>
          <label>Caducidad<select value={days} onChange={(event) => setDays(Number(event.target.value))}>
            <option value={1}>1 día</option><option value={7}>7 días</option><option value={30}>30 días</option><option value={90}>90 días</option>
          </select></label>
          {accounts.map((account) => <fieldset key={account.id} disabled={busy}>
            <legend>{account.name}</legend>
            {permissions.map((permission) => <label className="agent-access-permission" key={permission}>
              <input type="checkbox" checked={currentGrants[account.id]?.includes(permission) || false}
                onChange={() => togglePermission(account.id, permission)} />{labels[permission]}
            </label>)}
          </fieldset>)}
          {!accounts.length && <p>Crea una cuenta para conceder acceso.</p>}
          <button type="submit" disabled={busy || loading || !name.trim() || !Object.keys(currentGrants).length}>Emitir token</button>
        </form>
        <h3>Tokens emitidos</h3>
        {loading ? <p>Cargando tokens…</p> : !tokens.length ? <p>No hay tokens emitidos.</p> : <ul className="agent-access-tokens">
          {tokens.map((token) => <li key={token.id}>
            <strong>{token.name}</strong>
            <span>{token.revoked_at ? 'Revocado' : new Date(token.expires_at).getTime() <= Date.now() ? 'Caducado' : 'Activo'} · Caduca {new Date(token.expires_at).toLocaleString()}</span>
            <ul>{Object.entries(token.grants).map(([id, values]) => <li key={id}>
              {accounts.find((account) => account.id === id)?.name || id}: {values.map((p) => labels[p]).join(', ')}
            </li>)}</ul>
            {!Object.keys(token.grants).length && <span>Sin cuentas concedidas</span>}
            {!token.revoked_at && <button type="button" disabled={busy} onClick={() => revoke(token.id)} aria-label={`Revocar ${token.name}`}>Revocar</button>}
          </li>)}
        </ul>}
      </div>}
    </section>
  );
}
