import hashlib
import json
import secrets
import uuid
from datetime import datetime, timezone

from application.agent_errors import AgentAPIError

from .agent_schema import PERMISSION_NAMES

PERMISSIONS = frozenset(PERMISSION_NAMES)


def now_utc():
    return datetime.now(timezone.utc)


class AgentTokenRepository:
    def __init__(self, repository):
        self.repository = repository

    def issue(self, name, grants, expires_at):
        if expires_at <= now_utc():
            raise AgentAPIError(422, "invalid_expiry", "La caducidad debe estar en el futuro.")
        token_id = str(uuid.uuid4())
        secret = "ba_" + secrets.token_urlsafe(32)
        created_at = now_utc().isoformat()
        with self.repository.transaction() as conn:
            for account_id, permissions in grants.items():
                self.repository.get_account(account_id)
                if not permissions or not set(permissions) <= PERMISSIONS:
                    raise AgentAPIError(422, "invalid_permissions", "Selecciona permisos explícitos por cuenta.")
            conn.execute(
                "INSERT INTO agent_tokens VALUES (?, ?, ?, ?, ?, NULL)",
                (token_id, name, hashlib.sha256(secret.encode()).hexdigest(), created_at, expires_at.isoformat()),
            )
            conn.executemany("INSERT INTO agent_grants VALUES (?, ?, ?)", [
                (token_id, account_id, permission)
                for account_id, permissions in grants.items() for permission in set(permissions)
            ])
        return {"id": token_id, "name": name, "created_at": created_at,
                "expires_at": expires_at.isoformat(), "revoked_at": None, "grants": grants, "secret": secret}

    def authenticate(self, secret):
        with self.repository._connect() as conn:
            row = conn.execute(
                "SELECT id, expires_at, revoked_at FROM agent_tokens WHERE secret_hash = ?",
                (hashlib.sha256(secret.encode()).hexdigest(),),
            ).fetchone()
        if not row or row[2] is not None or datetime.fromisoformat(row[1]) <= now_utc():
            raise AgentAPIError(401, "invalid_token", "Token ausente, inválido, revocado o caducado.")
        return row[0]

    def grants(self, token_id):
        with self.repository._connect() as conn:
            rows = conn.execute(
                "SELECT account_id, permission FROM agent_grants WHERE token_id = ? ORDER BY account_id, permission",
                (token_id,),
            ).fetchall()
        grants = {}
        for account_id, permission in rows:
            grants.setdefault(account_id, []).append(permission)
        return grants

    def authorize(self, secret, account_id, permission):
        token_id = self.authenticate(secret)
        if permission not in self.grants(token_id).get(account_id, []):
            raise AgentAPIError(403, "permission_denied", "El token no concede esta operación en esta cuenta.")
        return token_id

    def list(self):
        with self.repository.transaction(write=False) as conn:
            rows = conn.execute(
                "SELECT id, name, created_at, expires_at, revoked_at FROM agent_tokens ORDER BY created_at DESC"
            ).fetchall()
            return [dict(zip(("id", "name", "created_at", "expires_at", "revoked_at"), row),
                         grants=self.grants(row[0])) for row in rows]

    def _public(self, row):
        return dict(zip(("id", "name", "created_at", "expires_at", "revoked_at"), row),
                     grants=self.grants(row[0]))

    def _require_active(self, conn, token_id):
        row = conn.execute(
            "SELECT id, name, created_at, expires_at, revoked_at FROM agent_tokens WHERE id = ?",
            (token_id,),
        ).fetchone()
        if row is None:
            raise AgentAPIError(404, "token_not_found", "Token no encontrado.")
        if row[4] is not None or datetime.fromisoformat(row[3]) <= now_utc():
            raise AgentAPIError(409, "token_not_active", "Solo se pueden editar o rotar tokens activos.")
        return row

    def _validate_grants(self, grants):
        if not grants:
            raise AgentAPIError(422, "invalid_permissions", "Selecciona permisos explícitos por cuenta.")
        for account_id, permissions in grants.items():
            self.repository.get_account(account_id)
            if not permissions or not set(permissions) <= PERMISSIONS:
                raise AgentAPIError(422, "invalid_permissions", "Selecciona permisos explícitos por cuenta.")

    def update_grants(self, token_id, grants):
        with self.repository.transaction() as conn:
            row = self._require_active(conn, token_id)
            self._validate_grants(grants)
            conn.execute("DELETE FROM agent_grants WHERE token_id = ?", (token_id,))
            conn.executemany("INSERT INTO agent_grants VALUES (?, ?, ?)", [
                (token_id, account_id, permission)
                for account_id, permissions in grants.items() for permission in dict.fromkeys(permissions)
            ])
            return self._public(row)

    def rotate(self, token_id):
        secret = "ba_" + secrets.token_urlsafe(32)
        with self.repository.transaction() as conn:
            row = self._require_active(conn, token_id)
            conn.execute(
                "UPDATE agent_tokens SET secret_hash = ? WHERE id = ?",
                (hashlib.sha256(secret.encode()).hexdigest(), token_id),
            )
            return {**self._public(row), "secret": secret}

    def revoke(self, token_id):
        with self.repository.transaction() as conn:
            result = conn.execute(
                "UPDATE agent_tokens SET revoked_at = COALESCE(revoked_at, ?) WHERE id = ?",
                (now_utc().isoformat(), token_id),
            )
            if not result.rowcount:
                raise AgentAPIError(404, "token_not_found", "Token no encontrado.")

    def version(self, movement_id):
        with self.repository._connect() as conn:
            return str(conn.execute(
                "SELECT version FROM agent_movement_versions WHERE movement_id = ?", (str(movement_id),),
            ).fetchone()[0])

    def replay(self, token_id, account_id, key, request_hash):
        with self.repository._connect() as conn:
            row = conn.execute(
                "SELECT request_hash, response_json FROM agent_idempotency WHERE token_id = ? AND account_id = ? AND key = ?",
                (token_id, account_id, key),
            ).fetchone()
        if row and row[0] != request_hash:
            raise AgentAPIError(409, "idempotency_conflict", "La clave ya se usó con otro cuerpo; usa una clave nueva.")
        return json.loads(row[1]) if row else None

    def remember(self, token_id, account_id, key, request_hash, result):
        with self.repository._connect() as conn:
            conn.execute("INSERT INTO agent_idempotency VALUES (?, ?, ?, ?, ?)",
                         (token_id, account_id, key, request_hash, json.dumps(result)))

    def audit(self, token_id, account_id, resource_type, resource_id, operation, fields,
              movement_id=None):
        with self.repository._connect() as conn:
            conn.execute(
                "INSERT INTO agent_audit (token_id, account_id, resource_type, resource_id, movement_id, "
                "operation, occurred_at, changed_fields_json) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (token_id, account_id, resource_type, str(resource_id),
                 str(movement_id) if movement_id is not None else None,
                 operation, now_utc().isoformat(), json.dumps(sorted(fields))),
            )
