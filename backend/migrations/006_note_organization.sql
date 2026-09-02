-- T08 user-owned flat categories, tags, and formal-note assignments.
CREATE TABLE IF NOT EXISTS app_categories (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
    name text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, user_id),
    UNIQUE (user_id, name)
);

CREATE TABLE IF NOT EXISTS app_tags (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
    name text NOT NULL,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, user_id),
    UNIQUE (user_id, name)
);

ALTER TABLE app_formal_notes
    ADD COLUMN IF NOT EXISTS category_id uuid;

CREATE UNIQUE INDEX IF NOT EXISTS app_formal_notes_id_user_idx
    ON app_formal_notes (id, user_id);

ALTER TABLE app_formal_notes
    ADD CONSTRAINT app_formal_notes_category_owner_fk
    FOREIGN KEY (category_id, user_id)
    REFERENCES app_categories(id, user_id)
    ON DELETE SET NULL (category_id);

CREATE TABLE IF NOT EXISTS app_note_tags (
    note_id uuid NOT NULL,
    user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
    tag_id uuid NOT NULL,
    position integer NOT NULL DEFAULT 0,
    PRIMARY KEY (note_id, tag_id),
    CONSTRAINT app_note_tags_note_owner_fk
        FOREIGN KEY (note_id, user_id)
        REFERENCES app_formal_notes(id, user_id)
        ON DELETE CASCADE,
    CONSTRAINT app_note_tags_tag_owner_fk
        FOREIGN KEY (tag_id, user_id)
        REFERENCES app_tags(id, user_id)
        ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS app_categories_user_name_idx ON app_categories (user_id, name ASC);
CREATE INDEX IF NOT EXISTS app_tags_user_name_idx ON app_tags (user_id, name ASC);
CREATE INDEX IF NOT EXISTS app_formal_notes_category_idx ON app_formal_notes (category_id);
CREATE INDEX IF NOT EXISTS app_note_tags_tag_idx ON app_note_tags (tag_id, note_id);

INSERT INTO app_runtime_metadata (key, value)
VALUES ('runtime_contract', 't08')
ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now();
