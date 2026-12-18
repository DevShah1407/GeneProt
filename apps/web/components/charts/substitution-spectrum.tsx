"use client";

import type {VariantEvidence} from "@/lib/api";

export function SubstitutionSpectrum({variants}: {
  variants: VariantEvidence[]; selectedVariantId?: string; onSelectVariant: (id: string) => void;
}) {
  const scored = variants.filter((item) => item.scored && item.variantType.toLowerCase() === "snv");
  const counts = new Map<string, number>();
  for (const item of scored) counts.set(`${item.ref}>${item.alt}`, (counts.get(`${item.ref}>${item.alt}`) ?? 0) + 1);
  const rows = Array.from(counts.entries()).sort();
  const max = Math.max(...rows.map(([, count]) => count), 1);
  return (
    <figure className="chart-figure compact-chart">
      <figcaption><span>04 / CHANGE</span><strong>Substitution spectrum</strong><small>Count of scored SNVs</small></figcaption>
      <p className="chart-annotation">Raw REF → ALT counts, not trinucleotide SBS96 or inferred somatic signatures. SigProfiler matrices are registered separately above.</p>
      <svg role="img" aria-label="Substitution spectrum, count of scored SNVs" viewBox={`0 0 520 ${Math.max(250, rows.length * 35 + 65)}`}>
        {rows.map(([label, count], index) => {
          const width = count / max * 330;
          return <g key={label}><text className="rank-label" x="80" y={index * 35 + 48} textAnchor="end">{label}</text><rect className="distribution-bar" x="94" y={index * 35 + 35} width={width} height="14" /><text className="rank-value" x={102 + width} y={index * 35 + 47}>{count}</text></g>;
        })}
      </svg>
      <details className="chart-data"><summary>View substitution spectrum data</summary><table aria-label="Substitution spectrum data"><thead><tr><th>Substitution</th><th>Scored SNV count</th></tr></thead><tbody>{rows.map(([label, count]) => <tr key={label}><td>{label}</td><td>{count}</td></tr>)}</tbody></table></details>
    </figure>
  );
}
