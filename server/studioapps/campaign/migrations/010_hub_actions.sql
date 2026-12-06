-- 010: StudioHub's automations calling Campaign (contract 2). The table the hub's mail already
-- uses now also keeps which action a key was for and a fingerprint of its input, for 7 days.
ALTER TABLE hub_actions ADD COLUMN action TEXT NOT NULL DEFAULT '';
ALTER TABLE hub_actions ADD COLUMN fingerprint TEXT NOT NULL DEFAULT '';
CREATE INDEX IF NOT EXISTS hub_actions_by_age ON hub_actions (created_at);
