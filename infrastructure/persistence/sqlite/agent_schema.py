MOVEMENT_VERSION_UPDATE_TRIGGER = """
CREATE TRIGGER IF NOT EXISTS agent_movement_update_version AFTER UPDATE ON movements
BEGIN
    INSERT INTO agent_movement_versions VALUES (NEW.id, 1)
    ON CONFLICT(movement_id) DO UPDATE SET version = version + 1;
END;
"""

# Catálogo único de permisos. Los grants existentes no se amplían: un token
# emitido antes de v0.4.0 conserva exactamente los permisos que se le dieron.
PERMISSION_NAMES = (
    "movements:read", "movements:create", "movements:update", "movements:delete",
    "balances:read", "expenses:read",
    "budgets:read", "budgets:write", "budgets:delete",
    "transfers:read", "transfers:write", "transfers:delete",
    "holdings:read", "holdings:write",
    "kpis:read", "consolidated:read", "monthly:read",
)

AUDIT_OPERATIONS = ("create", "update", "delete", "close", "rename")

AGENT_GRANTS_SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_grants (
    token_id TEXT NOT NULL REFERENCES agent_tokens(id) ON DELETE CASCADE,
    account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    permission TEXT NOT NULL CHECK (permission IN (%s)),
    PRIMARY KEY (token_id, account_id, permission)
);
""" % ", ".join("'{}'".format(name) for name in PERMISSION_NAMES)

AGENT_AUDIT_SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_audit (
    id INTEGER PRIMARY KEY,
    token_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    resource_type TEXT NOT NULL,
    resource_id TEXT NOT NULL,
    movement_id TEXT,
    operation TEXT NOT NULL CHECK (operation IN (%s)),
    occurred_at TEXT NOT NULL,
    changed_fields_json TEXT NOT NULL
);
""" % ", ".join("'{}'".format(name) for name in AUDIT_OPERATIONS)

AGENT_SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_tokens (
    id TEXT NOT NULL PRIMARY KEY,
    name TEXT NOT NULL,
    secret_hash TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    revoked_at TEXT
);
""" + AGENT_GRANTS_SCHEMA + """
CREATE TABLE IF NOT EXISTS agent_movement_versions (
    movement_id TEXT NOT NULL PRIMARY KEY,
    version INTEGER NOT NULL
);
CREATE TRIGGER IF NOT EXISTS agent_movement_insert_version AFTER INSERT ON movements
BEGIN
    INSERT INTO agent_movement_versions VALUES (NEW.id, 1)
    ON CONFLICT(movement_id) DO UPDATE SET version = version + 1;
END;
""" + MOVEMENT_VERSION_UPDATE_TRIGGER + """
CREATE TABLE IF NOT EXISTS agent_idempotency (
    token_id TEXT NOT NULL REFERENCES agent_tokens(id),
    account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    key TEXT NOT NULL,
    request_hash TEXT NOT NULL,
    response_json TEXT NOT NULL,
    PRIMARY KEY (token_id, account_id, key)
);
""" + AGENT_AUDIT_SCHEMA + """
INSERT OR IGNORE INTO agent_movement_versions SELECT id, 1 FROM movements;
"""
