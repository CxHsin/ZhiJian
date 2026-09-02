-- T07 user-owned image assets, drafts, and provisional OCR attempts.
ALTER TABLE app_formal_notes
    ADD COLUMN IF NOT EXISTS source_image_id uuid,
    ADD COLUMN IF NOT EXISTS source_image_storage_key text,
    ADD COLUMN IF NOT EXISTS source_image_filename text,
    ADD COLUMN IF NOT EXISTS source_image_content_type text,
    ADD COLUMN IF NOT EXISTS source_image_size bigint,
    ADD COLUMN IF NOT EXISTS source_image_sha256 text,
    ADD COLUMN IF NOT EXISTS latest_ocr_text text,
    ADD COLUMN IF NOT EXISTS latest_ocr_blocks jsonb;

CREATE TABLE IF NOT EXISTS app_note_drafts (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
    title text NOT NULL,
    review_body text NOT NULL DEFAULT '',
    status text NOT NULL DEFAULT 'draft' CHECK (status IN ('draft', 'formalized')),
    formal_note_id uuid REFERENCES app_formal_notes(id) ON DELETE SET NULL,
    image_id uuid NOT NULL,
    image_storage_key text NOT NULL,
    image_original_filename text NOT NULL,
    image_content_type text NOT NULL,
    image_size bigint NOT NULL,
    image_sha256 text NOT NULL,
    latest_ocr_result_id uuid,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now()
);

CREATE INDEX IF NOT EXISTS app_note_drafts_user_updated_idx
    ON app_note_drafts (user_id, updated_at DESC, id ASC);

CREATE TABLE IF NOT EXISTS app_ocr_results (
    id uuid PRIMARY KEY,
    draft_id uuid NOT NULL REFERENCES app_note_drafts(id) ON DELETE CASCADE,
    user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
    status text NOT NULL CHECK (status IN ('success', 'failed')),
    raw_text text,
    blocks jsonb,
    failure_category text,
    recovery_direction text,
    created_at timestamptz NOT NULL DEFAULT now()
);

ALTER TABLE app_note_drafts
    ADD CONSTRAINT app_note_drafts_latest_ocr_fk
    FOREIGN KEY (latest_ocr_result_id) REFERENCES app_ocr_results(id) ON DELETE SET NULL;

INSERT INTO app_runtime_metadata (key, value)
VALUES ('runtime_contract', 't07')
ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now();
