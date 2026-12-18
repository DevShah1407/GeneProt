CREATE TABLE IF NOT EXISTS enrichment_term_genes (
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    display_rank INTEGER NOT NULL,
    gene TEXT NOT NULL,
    term_order INTEGER NOT NULL,
    PRIMARY KEY (run_id, display_rank, gene),
    FOREIGN KEY (run_id, display_rank)
        REFERENCES enrichment_terms(run_id, display_rank) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_enrichment_term_genes_gene
ON enrichment_term_genes(run_id, gene, term_order);

INSERT OR IGNORE INTO enrichment_term_genes (run_id, display_rank, gene, term_order)
SELECT run_id, display_rank, gene, 0 FROM enrichment_terms WHERE gene <> '';
