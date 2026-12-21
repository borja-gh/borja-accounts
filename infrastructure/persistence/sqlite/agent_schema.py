MOVEMENT_VERSION_UPDATE_TRIGGER = """
CREATE TRIGGER IF NOT EXISTS agent_movement_update_version AFTER UPDATE ON movements
BEGIN
    INSERT INTO agent_movement_versions VALUES (NEW.id, 1)
    ON CONFLICT(movement_id) DO UPDATE SET version = version + 1;
END;
"""

AGENT_SCHEMA = """
CREATE TABLE IF NOT EXISTS agent_tokens (
    id TEXT NOT NULL PRIMARY KEY,
    name TEXT NOT NULL,
    secret_hash TEXT NOT NULL UNIQUE,
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    revoked_at TEXT
);
CREATE TABLE IF NOT EXISTS agent_grants (
    token_id TEXT NOT NULL REFERENCES agent_tokens(id) ON DELETE CASCADE,
    account_id TEXT NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
    permission TEXT NOT NULL CHECK (permission IN (
        'movements:read', 'movements:create', 'movements:update', 'balances:read', 'expenses:read'
    )),
    PRIMARY KEY (token_id, account_id, permission)
);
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
CREATE TABLE IF NOT EXISTS agent_audit (
    id INTEGER PRIMARY KEY,
    token_id TEXT NOT NULL,
    account_id TEXT NOT NULL,
    movement_id TEXT NOT NULL,
    operation TEXT NOT NULL CHECK (operation IN ('create', 'update')),
    occurred_at TEXT NOT NULL,
    changed_fields_json TEXT NOT NULL
);
INSERT OR IGNORE INTO agent_movement_versions SELECT id, 1 FROM movements;
"""
