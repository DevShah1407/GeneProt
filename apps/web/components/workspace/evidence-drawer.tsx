import type {VariantEvidence} from "@/lib/api";

export function EvidenceDrawer({variant}: {variant: VariantEvidence | undefined}) {
  return (
    <aside className="evidence-drawer" aria-label="Selected evidence">
      <div className="drawer-heading">
        <span className="eyebrow">Selected evidence</span>
        <span className="drawer-index">PROVENANCE / RECORD</span>
      </div>
      {variant ? (
        <>
          <h2>{variant.gene ?? "Unassigned gene"}</h2>
          <p className="protein-change">{variant.proteinChange ?? "Protein change unavailable"}</p>
          <dl>
            <div><dt>Coordinate</dt><dd>chr{variant.chrom}:{variant.position}</dd></div>
            <div><dt>Alleles</dt><dd>{variant.ref} → {variant.alt}</dd></div>
            <div><dt>Distance</dt><dd>{variant.embeddingDistance === null ? "Not scored" : variant.embeddingDistance.toFixed(4)}</dd></div>
            <div><dt>Score rank</dt><dd>{variant.scoreRank === null ? "Not ranked" : `Rank ${variant.scoreRank}`}</dd></div>
            <div><dt>Subset</dt><dd>{variant.legacySubset ? "Included in legacy subset" : "Excluded from legacy subset"}</dd></div>
          </dl>
          {variant.unscoredReason ? <p className="drawer-warning">Deferred: {variant.unscoredReason.replaceAll("_", " ")}</p> : null}
          <p className="record-id">{variant.variantId}</p>
        </>
      ) : (
        <div className="drawer-empty">
          <strong>No record selected</strong>
          <p>Select a coordinate in the table to pin its provenance here. Selection persists in the URL.</p>
        </div>
      )}
    </aside>
  );
}
