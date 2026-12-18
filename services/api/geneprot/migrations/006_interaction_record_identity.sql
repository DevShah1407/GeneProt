-- Notebook cell 41 removes exact duplicate rows, not records sharing only
-- gene/drug/score. Preserve different mechanism and source evidence.
CREATE TABLE interaction_records_revised (
    id TEXT PRIMARY KEY,
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    gene TEXT NOT NULL,
    drug_name TEXT NOT NULL,
    interaction_score REAL,
    interaction_types_json TEXT NOT NULL DEFAULT '[]',
    sources_json TEXT NOT NULL DEFAULT '[]',
    unavailable_fields_json TEXT NOT NULL DEFAULT '[]',
    source_state TEXT NOT NULL
);

INSERT INTO interaction_records_revised
SELECT id, run_id, gene, drug_name, interaction_score, interaction_types_json,
       sources_json, unavailable_fields_json, source_state
FROM interaction_records;

DROP TABLE interaction_records;
ALTER TABLE interaction_records_revised RENAME TO interaction_records;

CREATE INDEX idx_interaction_records_run_gene
ON interaction_records(run_id, gene);
