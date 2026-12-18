"use client";

import type {VariantEvidence} from "@/lib/api";

export function GeneRanking({variants, selectedVariantId, onSelectVariant, cutoff}: {
  variants: VariantEvidence[]; selectedVariantId?: string; onSelectVariant: (id: string) => void; cutoff?: number;
}) {
  const ranked = variants.filter((item) => item.embeddingDistance !== null).sort((a, b) => (b.embeddingDistance ?? 0) - (a.embeddingDistance ?? 0));
  const max = Math.max(...ranked.map((item) => item.embeddingDistance ?? 0), 1);
  const cutoffX = cutoff === undefined ? null : 126 + (cutoff / max) * 580;
  return (
    <figure className="chart-figure ranking-figure">
      <figcaption><span>02 / RANKING</span><strong>Gene ranking</strong><small>{cutoff === undefined ? "Threshold line unavailable in this view" : `Selection cutoff · ${cutoff.toFixed(4)} · archived notebook rule`}</small></figcaption>
      <p className="chart-annotation">{cutoff === undefined ? "The live selection cutoff is retained in the enrichment artifact; no threshold line is inferred here." : `Selection cutoff: ${cutoff.toFixed(4)}. This is the provisional archived threshold.`}</p>
      <svg role="img" aria-label="Gene ranking by embedding distance" viewBox={`0 0 760 ${Math.max(230, ranked.length * 29 + 48)}`}>
        {cutoffX === null ? null : <line className="cutoff-line" x1={cutoffX} x2={cutoffX} y1="14" y2={ranked.length * 29 + 12} />}
        {ranked.map((variant, index) => {
          const width = ((variant.embeddingDistance ?? 0) / max) * 580;
          return <g className={variant.variantId === selectedVariantId ? "rank-row is-selected" : "rank-row"} key={variant.variantId} onClick={() => onSelectVariant(variant.variantId)} onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); onSelectVariant(variant.variantId); } }} aria-label={`${variant.gene ?? "Unassigned"}, rank ${index + 1}, distance ${variant.embeddingDistance?.toFixed(4)}`} aria-pressed={variant.variantId === selectedVariantId} role="button" tabIndex={0}>
            <text className="rank-label" x="112" y={index * 29 + 29} textAnchor="end">{variant.gene ?? "Unassigned"}</text>
            <rect height="12" width={Math.max(width, 2)} x="126" y={index * 29 + 18} />
            <text className="rank-value" x={Math.min(718, 134 + width)} y={index * 29 + 28}>{variant.embeddingDistance?.toFixed(4)}</text>
          </g>;
        })}
      </svg>
    </figure>
  );
}
