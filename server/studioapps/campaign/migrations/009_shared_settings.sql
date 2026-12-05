-- 009 (0.11): the business details shared with StudioHub (studioapps.settings), and the
-- transactional email the hub hands to Notifications (studioapps.mail's queue).

CREATE TABLE IF NOT EXISTS shared_settings (
    section    TEXT PRIMARY KEY,
    value      TEXT NOT NULL,
    source     TEXT NOT NULL DEFAULT 'app' CHECK (source IN ('app', 'hub')),
    updated_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS shared_settings_state (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS mail_queue (
    id              TEXT PRIMARY KEY,
    message         TEXT NOT NULL,
    status          TEXT NOT NULL DEFAULT 'waiting' CHECK (status IN ('waiting', 'sent', 'failed')),
    attempts        INTEGER NOT NULL DEFAULT 0,
    next_attempt_at TEXT NOT NULL,
    last_error      TEXT NOT NULL DEFAULT '',
    created_at      TEXT NOT NULL,
    sent_at         TEXT
);
CREATE INDEX IF NOT EXISTS mail_queue_due ON mail_queue (status, next_attempt_at);
-- The hub's Idempotency-Key for each message it handed over, so a retry isn't sent twice.
CREATE TABLE IF NOT EXISTS hub_actions (
    key        TEXT PRIMARY KEY,
    result     TEXT NOT NULL,
    created_at TEXT NOT NULL
);
