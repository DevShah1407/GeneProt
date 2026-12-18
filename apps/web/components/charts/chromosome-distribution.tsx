"use client";

import type {VariantEvidence} from "@/lib/api";

export function ChromosomeDistribution({variants, onSelectVariant}: {
  variants: VariantEvidence[]; selectedVariantId?: string; onSelectVariant: (id: string) => void;
}) {
  const groups = Array.from(new Set(variants.map((item) => item.chrom))).sort((a, b) => {
    if (a === "X") return 1;
    if (b === "X") return -1;
    return Number(a) - Number(b);
  });
  const max = Math.max(...groups.map((chrom) => variants.filter((item) => item.chrom === chrom).length), 1);
  return (
    <figure className="chart-figure compact-chart">
      <figcaption><span>03 / LOCUS</span><strong>Chromosome distribution</strong><small>Count of input records · categorical chromosome labels</small></figcaption>
      <svg role="img" aria-label="Variants per chromosome" viewBox="0 0 520 250">
        {groups.map((chrom, index) => {
          const members = variants.filter((item) => item.chrom === chrom);
          const height = members.length / max * 150;
          const x = 45 + index * (430 / groups.length);
          return <g key={chrom} aria-label={`Chromosome ${chrom}, ${members.length} records; select first record`} onClick={() => members[0] && onSelectVariant(members[0].variantId)} onKeyDown={(event) => { if ((event.key === "Enter" || event.key === " ") && members[0]) { event.preventDefault(); onSelectVariant(members[0].variantId); } }} role="button" tabIndex={0}>
            <rect className="distribution-bar" height={height} width="24" x={x} y={196 - height} />
            <text className="chart-tick" x={x + 12} y="218" textAnchor="middle">{chrom}</text>
            <text className="rank-value" x={x + 12} y={188 - height} textAnchor="middle">{members.length}</text>
          </g>;
        })}
        <line className="chart-axis" x1="36" x2="488" y1="196" y2="196" />
      </svg>
    </figure>
  );
}
