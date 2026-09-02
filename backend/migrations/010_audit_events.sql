-- T14 safe audit events with no private content or secret-bearing columns.
CREATE TABLE IF NOT EXISTS app_audit_events (
    id uuid PRIMARY KEY,
    actor text NOT NULL,
    occurred_at timestamptz NOT NULL DEFAULT now(),
    action text NOT NULL,
    object_id text NOT NULL,
    outcome text NOT NULL CHECK (outcome IN ('success', 'failure')),
    metadata jsonb NOT NULL DEFAULT '{}'::jsonb
);

CREATE INDEX IF NOT EXISTS app_audit_events_time_idx
    ON app_audit_events (occurred_at DESC, id DESC);

INSERT INTO app_runtime_metadata (key, value)
VALUES ('runtime_contract', 't14')
ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now();
