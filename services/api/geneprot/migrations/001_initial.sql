CREATE TABLE IF NOT EXISTS runs (
    id TEXT PRIMARY KEY,
    source_state TEXT NOT NULL CHECK (source_state IN ('archived_demo', 'live_run', 'test_fixture')),
    status TEXT NOT NULL CHECK (status IN ('queued', 'running', 'completed', 'partial', 'failed', 'cancelled', 'dependency_unavailable')),
    sample_id TEXT,
    display_name TEXT NOT NULL,
    declared_assembly TEXT,
    detected_assembly TEXT,
    scientific_profile TEXT NOT NULL,
    idempotency_key TEXT UNIQUE,
    input_sha256 TEXT,
    config_sha256 TEXT,
    engine_version TEXT NOT NULL,
    cancel_requested_at TEXT,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    completed_at TEXT,
    known_issues_json TEXT NOT NULL DEFAULT '[]',
    dependency_snapshot_json TEXT NOT NULL DEFAULT '{}',
    read_only INTEGER NOT NULL DEFAULT 0 CHECK (read_only IN (0, 1))
);

CREATE TABLE IF NOT EXISTS run_stages (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    stage_key TEXT NOT NULL,
    ordinal INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('pending', 'queued', 'claimed', 'running', 'completed', 'failed', 'interrupted', 'cancelling', 'cancelled', 'dependency_unavailable', 'not_applicable')),
    attempt_count INTEGER NOT NULL DEFAULT 0,
    max_attempts INTEGER NOT NULL DEFAULT 3,
    input_fingerprint TEXT NOT NULL,
    failure_code TEXT,
    message TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    started_at TEXT,
    completed_at TEXT,
    UNIQUE (run_id, stage_key),
    UNIQUE (run_id, ordinal)
);

CREATE INDEX IF NOT EXISTS idx_run_stages_eligible
ON run_stages(status, ordinal, created_at);

CREATE TABLE IF NOT EXISTS stage_attempts (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    stage_key TEXT NOT NULL,
    attempt_number INTEGER NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('claimed', 'running', 'completed', 'failed', 'interrupted', 'cancelling', 'cancelled', 'dependency_unavailable')),
    lease_owner TEXT NOT NULL,
    lease_token TEXT NOT NULL UNIQUE,
    lease_expires_at TEXT NOT NULL,
    heartbeat_at TEXT NOT NULL,
    process_pid INTEGER,
    process_group_id INTEGER,
    process_start_identity TEXT,
    exit_code INTEGER,
    error_summary TEXT,
    started_at TEXT NOT NULL,
    ended_at TEXT,
    UNIQUE (run_id, stage_key, attempt_number),
    FOREIGN KEY (run_id, stage_key) REFERENCES run_stages(run_id, stage_key) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_attempts_expired
ON stage_attempts(status, lease_expires_at);

CREATE TABLE IF NOT EXISTS artifacts (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    stage_key TEXT NOT NULL,
    logical_name TEXT NOT NULL,
    relative_path TEXT NOT NULL,
    mime_type TEXT NOT NULL,
    size_bytes INTEGER NOT NULL CHECK (size_bytes >= 0),
    sha256 TEXT NOT NULL,
    source_state TEXT NOT NULL CHECK (source_state IN ('archived_demo', 'live_run', 'test_fixture')),
    schema_version TEXT NOT NULL,
    input_fingerprint TEXT NOT NULL,
    metadata_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    UNIQUE (run_id, stage_key, logical_name, input_fingerprint),
    FOREIGN KEY (run_id, stage_key) REFERENCES run_stages(run_id, stage_key) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS stage_events (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    stage_key TEXT,
    sequence INTEGER NOT NULL,
    severity TEXT NOT NULL CHECK (severity IN ('info', 'warning', 'error')),
    code TEXT NOT NULL,
    message TEXT NOT NULL,
    details_json TEXT NOT NULL DEFAULT '{}',
    created_at TEXT NOT NULL,
    UNIQUE (run_id, sequence)
);

CREATE TABLE IF NOT EXISTS variant_records (
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    variant_id TEXT NOT NULL,
    source_ordinal INTEGER NOT NULL,
    chrom TEXT NOT NULL,
    position INTEGER NOT NULL,
    source_ref TEXT NOT NULL,
    source_alt TEXT NOT NULL,
    vcf_ref TEXT NOT NULL,
    vcf_alt TEXT NOT NULL,
    gene TEXT,
    consequence TEXT,
    impact TEXT,
    coding_change TEXT,
    protein_change TEXT,
    variant_type TEXT NOT NULL,
    embedding_distance REAL,
    within_sample_percentile REAL,
    score_rank INTEGER,
    annotated INTEGER NOT NULL,
    scored INTEGER NOT NULL,
    gene_selected INTEGER NOT NULL,
    go_linked INTEGER NOT NULL,
    dgidb_matched INTEGER NOT NULL,
    legacy_subset INTEGER NOT NULL,
    unscored_reason TEXT,
    PRIMARY KEY (run_id, variant_id),
    UNIQUE (run_id, source_ordinal)
);

CREATE INDEX IF NOT EXISTS idx_variants_query
ON variant_records(run_id, impact, gene, score_rank, source_ordinal);

CREATE TABLE IF NOT EXISTS enrichment_terms (
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    display_rank INTEGER NOT NULL,
    library TEXT NOT NULL,
    term TEXT NOT NULL,
    go_id TEXT NOT NULL,
    gene TEXT NOT NULL,
    overlap_numerator INTEGER NOT NULL,
    overlap_denominator INTEGER NOT NULL,
    raw_p REAL,
    adjusted_p REAL NOT NULL,
    combined_score REAL,
    is_significant INTEGER NOT NULL,
    PRIMARY KEY (run_id, display_rank)
);

CREATE TABLE IF NOT EXISTS interaction_records (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    gene TEXT NOT NULL,
    drug_name TEXT NOT NULL,
    interaction_score REAL,
    interaction_types_json TEXT NOT NULL DEFAULT '[]',
    sources_json TEXT NOT NULL DEFAULT '[]',
    unavailable_fields_json TEXT NOT NULL DEFAULT '[]',
    source_state TEXT NOT NULL,
    UNIQUE (run_id, gene, drug_name, interaction_score)
);

CREATE TABLE IF NOT EXISTS interaction_summaries (
    run_id TEXT PRIMARY KEY REFERENCES runs(id) ON DELETE CASCADE,
    matched_genes_json TEXT NOT NULL,
    recorded_interaction_count INTEGER NOT NULL,
    displayed_results_json TEXT NOT NULL,
    raw_records_available INTEGER NOT NULL CHECK (raw_records_available IN (0, 1)),
    raw_records_unavailable_reason TEXT
);
