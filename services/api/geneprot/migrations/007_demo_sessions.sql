CREATE TABLE IF NOT EXISTS demo_sessions (
    id TEXT PRIMARY KEY,
    input_sha256 TEXT NOT NULL,
    selected_sample TEXT,
    header_samples_json TEXT NOT NULL,
    header_assembly TEXT,
    record_count INTEGER NOT NULL,
    identity_status TEXT NOT NULL CHECK (
        identity_status IN ('notebook_capture_match', 'unverified_preview')
    ),
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_demo_sessions_expires_at ON demo_sessions(expires_at);
