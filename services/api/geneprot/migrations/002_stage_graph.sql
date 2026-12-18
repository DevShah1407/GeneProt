CREATE TABLE IF NOT EXISTS stage_dependencies (
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    stage_key TEXT NOT NULL,
    upstream_stage_key TEXT NOT NULL,
    PRIMARY KEY (run_id, stage_key, upstream_stage_key),
    FOREIGN KEY (run_id, stage_key) REFERENCES run_stages(run_id, stage_key) ON DELETE CASCADE,
    FOREIGN KEY (run_id, upstream_stage_key) REFERENCES run_stages(run_id, stage_key) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_stage_dependencies_upstream
ON stage_dependencies(run_id, upstream_stage_key);
