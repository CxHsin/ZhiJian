-- T04 user-owned AI service configuration metadata and encrypted API Keys.
CREATE TABLE IF NOT EXISTS app_ai_service_configs (
    id uuid PRIMARY KEY,
    user_id uuid NOT NULL REFERENCES app_users(id) ON DELETE CASCADE,
    capability text NOT NULL CHECK (capability IN ('ocr', 'embedding', 'llm')),
    service_type text NOT NULL,
    endpoint text NOT NULL,
    model text,
    dimension integer,
    timeout_seconds double precision NOT NULL DEFAULT 10.0,
    max_retries integer NOT NULL DEFAULT 2,
    encrypted_api_key bytea NOT NULL,
    status text NOT NULL DEFAULT 'available'
        CHECK (status IN ('available', 'unavailable')),
    failure_category text,
    created_at timestamptz NOT NULL DEFAULT now(),
    updated_at timestamptz NOT NULL DEFAULT now(),
    UNIQUE (user_id, capability)
);

CREATE INDEX IF NOT EXISTS app_ai_service_configs_user_id_idx
    ON app_ai_service_configs (user_id);

INSERT INTO app_runtime_metadata (key, value)
VALUES ('runtime_contract', 't04')
ON CONFLICT (key) DO UPDATE
SET value = EXCLUDED.value,
    updated_at = now();
