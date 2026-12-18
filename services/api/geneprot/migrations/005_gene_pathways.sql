CREATE TABLE IF NOT EXISTS gene_pathways (
    run_id TEXT NOT NULL REFERENCES runs(id) ON DELETE CASCADE,
    gene TEXT NOT NULL,
    term_order INTEGER NOT NULL,
    term TEXT NOT NULL,
    PRIMARY KEY (run_id, gene, term_order)
);

CREATE INDEX IF NOT EXISTS idx_gene_pathways_run_gene
ON gene_pathways(run_id, gene, term_order);

INSERT OR IGNORE INTO gene_pathways (run_id, gene, term_order, term)
SELECT run_id, gene, term_order, term FROM (
    SELECT g.run_id, g.gene, t.term,
           ROW_NUMBER() OVER (
               PARTITION BY g.run_id, g.gene
               ORDER BY t.display_rank, g.term_order
           ) - 1 AS term_order
    FROM enrichment_term_genes g
    JOIN enrichment_terms t
      ON t.run_id = g.run_id AND t.display_rank = g.display_rank
    WHERE t.is_significant = 1
) WHERE term_order < 3;
