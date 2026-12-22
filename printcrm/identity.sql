ALTER TABLE settings ADD COLUMN crm_name TEXT NOT NULL DEFAULT 'PrintCRM';
ALTER TABLE settings ADD COLUMN crm_logo BLOB;
ALTER TABLE settings ADD COLUMN branding_version INTEGER NOT NULL DEFAULT 1;
ALTER TABLE settings ADD COLUMN yandex_enabled INTEGER NOT NULL DEFAULT 0;
ALTER TABLE settings ADD COLUMN yandex_client TEXT NOT NULL DEFAULT '';
ALTER TABLE settings ADD COLUMN yandex_origin TEXT NOT NULL DEFAULT '';
ALTER TABLE settings ADD COLUMN yandex_version INTEGER NOT NULL DEFAULT 1;
ALTER TABLE users ADD COLUMN yandex_id TEXT;
CREATE UNIQUE INDEX users_yandex ON users(yandex_id) WHERE yandex_id IS NOT NULL;
ALTER TABLE sessions ADD COLUMN via_yandex INTEGER NOT NULL DEFAULT 0;
CREATE TABLE yandex_flows(
 token TEXT PRIMARY KEY, expires INTEGER NOT NULL,
 state TEXT, verifier TEXT, version INTEGER NOT NULL,
 session_id TEXT REFERENCES sessions(token) ON DELETE CASCADE,
 second_factor INTEGER REFERENCES users(id) ON DELETE CASCADE,
 CHECK ((state IS NOT NULL) != (second_factor IS NOT NULL))
);
CREATE INDEX yandex_expiry ON yandex_flows(expires);
PRAGMA user_version=5;
