-- T06 user-owned formal notes for direct text entry.
CREATE TABLE IF NOT EXISTS app_formal_notes (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
    title text NOT NULL,
    body text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS app_formal_notes_user_updated_idx
    ON app_formal_notes (user_id, updated_at DESC, title ASC, id ASC);

INSERT INTO app_runtime_metadata (key, value)
VALUES ('runtime_contract', 't06')
ON CONFLICT (key) DO UPDATE
SET value = EXCLUDED.value,
    updated_at = now();
