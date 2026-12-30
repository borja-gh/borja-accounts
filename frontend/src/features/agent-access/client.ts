export const permissions = [
  'movements:read', 'movements:create', 'movements:update', 'movements:delete',
  'balances:read', 'expenses:read',
  'budgets:read', 'budgets:write', 'budgets:delete',
  'transfers:read', 'transfers:write', 'transfers:delete',
  'holdings:read', 'holdings:write',
  'kpis:read', 'consolidated:read', 'monthly:read',
] as const;

export type Permission = typeof permissions[number];
export interface AgentToken {
  id: string;
  name: string;
  created_at: string;
  expires_at: string;
  revoked_at: string | null;
  grants: Record<string, Permission[]>;
}
export interface IssuedToken extends AgentToken { secret: string }

export const connectionUrl = `${window.location.origin}/api/v1`;
export const openApiUrl = `${connectionUrl}/openapi.json`;

async function request<T>(path = '', options?: RequestInit): Promise<T> {
  const response = await fetch(`/api/agent-tokens${path}`, { ...options, cache: 'no-store' });
  if (!response.ok) {
    const body = await response.json();
    throw new Error(body.error?.message || 'No se pudo completar la operación.');
  }
  return response.status === 204 ? undefined as T : response.json();
}

export async function listTokens() {
  return (await request<{ tokens: AgentToken[] }>()).tokens;
}

export function issueToken(name: string, grants: Record<string, Permission[]>, days: number) {
  return request<IssuedToken>('', {
    method: 'POST', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name, grants, expires_at: new Date(Date.now() + days * 86400000).toISOString() }),
  });
}

export function revokeToken(id: string) {
  return request<void>(`/${encodeURIComponent(id)}/revoke`, { method: 'POST' });
}

export function updateTokenGrants(id: string, grants: Record<string, Permission[]>) {
  return request<AgentToken>(`/${encodeURIComponent(id)}`, {
    method: 'PUT', headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ grants }),
  });
}

export function rotateToken(id: string) {
  return request<IssuedToken>(`/${encodeURIComponent(id)}/rotate`, { method: 'POST' });
}
