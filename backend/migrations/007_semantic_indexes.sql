-- T10 durable semantic-index state, evidence chunks, and retryable jobs.
ALTER TABLE app_formal_notes
    ADD COLUMN IF NOT EXISTS content_version integer NOT NULL DEFAULT 1;

-- T08 created this ownership key as a unique index. Promote it to an explicit
-- constraint so PostgreSQL can use it for the composite child-table FKs below.
DO $$
BEGIN
    IF NOT EXISTS (
        SELECT 1 FROM pg_constraint
        WHERE conname = 'app_formal_notes_id_user_key'
    ) THEN
        ALTER TABLE app_formal_notes
            ADD CONSTRAINT app_formal_notes_id_user_key
            UNIQUE USING INDEX app_formal_notes_id_user_idx;
    END IF;
END
$$;

CREATE TABLE IF NOT EXISTS app_semantic_indexes (
    note_id uuid PRIMARY KEY REFERENCES app_formal_notes(id) ON DELETE CASCADE,
    user_id uuid NOT NULL,
    content_version integer NOT NULL CHECK (content_version > 0),
    status text NOT NULL CHECK (status IN ('pending', 'ready', 'failed', 'invalid', 'unavailable')),
    indexed_content_version integer,
    embedding_model text,
    embedding_dimension integer,
    failure_category text,
    recovery_direction text,
    active_job_id uuid,
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT app_semantic_indexes_note_owner_fk
        FOREIGN KEY (note_id, user_id)
        REFERENCES app_formal_notes(id, user_id)
        ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS app_semantic_index_jobs (
    id uuid PRIMARY KEY,
    note_id uuid NOT NULL,
    user_id uuid NOT NULL,
    content_version integer NOT NULL CHECK (content_version > 0),
    title text NOT NULL,
    body text NOT NULL,
    status text NOT NULL CHECK (status IN ('pending', 'processing', 'completed', 'failed', 'superseded')),
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    CONSTRAINT app_semantic_index_jobs_note_owner_fk
        FOREIGN KEY (note_id, user_id)
        REFERENCES app_formal_notes(id, user_id)
        ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS app_semantic_chunks (
    id uuid PRIMARY KEY,
    note_id uuid NOT NULL,
    user_id uuid NOT NULL,
    content_version integer NOT NULL CHECK (content_version > 0),
    chunk_index integer NOT NULL CHECK (chunk_index >= 0),
    title text NOT NULL,
    text text NOT NULL,
    source_start integer NOT NULL CHECK (source_start >= 0),
    source_end integer NOT NULL CHECK (source_end > source_start),
    embedding vector NOT NULL,
    CONSTRAINT app_semantic_chunks_note_owner_fk
        FOREIGN KEY (note_id, user_id)
        REFERENCES app_formal_notes(id, user_id)
        ON DELETE CASCADE,
    UNIQUE (note_id, content_version, chunk_index)
);

CREATE INDEX IF NOT EXISTS app_semantic_index_jobs_pending_idx
    ON app_semantic_index_jobs (status, created_at, id);
CREATE INDEX IF NOT EXISTS app_semantic_index_jobs_owner_idx
    ON app_semantic_index_jobs (user_id, status, created_at, id);
CREATE INDEX IF NOT EXISTS app_semantic_chunks_note_version_idx
    ON app_semantic_chunks (note_id, content_version, chunk_index);

INSERT INTO app_runtime_metadata (key, value)
VALUES ('runtime_contract', 't10')
ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now();
