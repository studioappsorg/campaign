-- 0.19: StudioHub's Contact app's id for each person, once the hub says (people.link, F10).
-- Campaign still matches by email without it.
ALTER TABLE contacts ADD COLUMN hub_contact_id TEXT NOT NULL DEFAULT '';
