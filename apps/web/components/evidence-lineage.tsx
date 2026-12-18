import type {RunCounts} from "@/lib/api";

const stages: Array<{key: keyof RunCounts; label: string; note: string}> = [
  {key: "inputRecords", label: "input records", note: "prepared VCF"},
  {key: "scoredSnvs", label: "scored SNVs", note: "two insertions deferred"},
  {key: "selectedGenes", label: "selected genes", note: "legacy score cutoff"},
  {key: "goLinkedRows", label: "GO-linked rows", note: "presentation subset"},
  {key: "dgidbMatchedGenes", label: "matched genes", note: "DGIdb response"},
];

export function EvidenceLineage({counts}: {counts: RunCounts}) {
  return (
    <div className="lineage-wrap">
      <ol className="lineage" data-testid="evidence-lineage">
        {stages.map((stage, index) => (
          <li key={stage.key}>
            <span className="lineage-index">0{index + 1}</span>
            <strong>{counts[stage.key]}</strong>
            <span className="lineage-label">{stage.label}</span>
            <small>{stage.note}</small>
          </li>
        ))}
      </ol>
      <div className="idh-branch">
        <span className="branch-pin" aria-hidden="true" />
        <div>
          <span className="eyebrow">Retained complete-table record</span>
          <p><strong>IDH1 p.Arg132His</strong> · rank 11</p>
          <small>Visible here; excluded from the legacy subset.</small>
        </div>
      </div>
    </div>
  );
}
