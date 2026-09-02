-- T12 user-owned note retrieval sessions remain separate from formal notes.
CREATE TABLE IF NOT EXISTS app_note_search_sessions (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
    title text NOT NULL,
    category_id uuid,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (id, user_id),
    CONSTRAINT app_note_search_sessions_category_owner_fk
        FOREIGN KEY (category_id, user_id)
        REFERENCES app_categories(id, user_id)
        ON DELETE SET NULL (category_id)
);

CREATE TABLE IF NOT EXISTS app_note_search_session_tags (
    session_id uuid NOT NULL,
    user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
    tag_id uuid NOT NULL,
    position integer NOT NULL DEFAULT 0,
    PRIMARY KEY (session_id, tag_id),
    CONSTRAINT app_note_search_session_tags_session_owner_fk
        FOREIGN KEY (session_id, user_id)
        REFERENCES app_note_search_sessions(id, user_id)
        ON DELETE CASCADE,
    CONSTRAINT app_note_search_session_tags_tag_owner_fk
        FOREIGN KEY (tag_id, user_id)
        REFERENCES app_tags(id, user_id)
        ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS app_note_search_messages (
    id uuid PRIMARY KEY,
    session_id uuid NOT NULL,
    user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
    role text NOT NULL CHECK (role IN ('user', 'assistant')),
    content text,
    citations jsonb NOT NULL DEFAULT '[]'::jsonb,
    retrieval jsonb,
    error jsonb,
    created_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT app_note_search_messages_session_owner_fk
        FOREIGN KEY (session_id, user_id)
        REFERENCES app_note_search_sessions(id, user_id)
        ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS app_note_search_sessions_user_updated_idx
    ON app_note_search_sessions (user_id, updated_at DESC, title ASC, id ASC);
CREATE INDEX IF NOT EXISTS app_note_search_messages_session_created_idx
    ON app_note_search_messages (session_id, created_at ASC, id ASC);

INSERT INTO app_runtime_metadata (key, value)
VALUES ('runtime_contract', 't12')
ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now();
