-- T13 shared aggregate runtime metrics for the API and independent Worker.
CREATE TABLE IF NOT EXISTS app_runtime_metrics (
    scope text PRIMARY KEY CHECK (scope IN ('http', 'ocr', 'embedding', 'llm')),
    requests bigint NOT NULL DEFAULT 0 CHECK (requests >= 0),
    successes bigint NOT NULL DEFAULT 0 CHECK (successes >= 0),
    failures bigint NOT NULL DEFAULT 0 CHECK (failures >= 0),
    latency_count bigint NOT NULL DEFAULT 0 CHECK (latency_count >= 0),
    latency_total_ms double precision NOT NULL DEFAULT 0 CHECK (latency_total_ms >= 0),
    latency_max_ms double precision CHECK (latency_max_ms >= 0),
    last_failure_category text,
    last_test_at timestamptz,
    last_status text,
    last_test_failure_category text,
    updated_at timestamptz NOT NULL DEFAULT now()
);

INSERT INTO app_runtime_metadata (key, value)
VALUES ('runtime_contract', 't13')
ON CONFLICT (key) DO UPDATE SET value = EXCLUDED.value, updated_at = now();
