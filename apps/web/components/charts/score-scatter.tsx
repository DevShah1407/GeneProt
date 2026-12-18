"use client";

import type {VariantEvidence} from "@/lib/api";

type Props = {
  variants: VariantEvidence[];
  selectedVariantId?: string;
  onSelectVariant: (variantId: string) => void;
};

export function ScoreScatter({variants, selectedVariantId, onSelectVariant}: Props) {
  const scored = variants.filter((item) => item.embeddingDistance !== null);
  const max = Math.max(...scored.map((item) => item.embeddingDistance ?? 0), 1);
  return (
    <figure className="chart-figure">
      <figcaption><span>01 / SCORE FIELD</span><strong>Embedding distance by source record</strong><small>Distance from wild-type embedding · arbitrary model units</small></figcaption>
      <svg role="img" aria-label="Embedding distance by source record" viewBox="0 0 760 260">
        <line className="chart-axis" x1="52" x2="730" y1="220" y2="220" />
        <line className="chart-axis" x1="52" x2="52" y1="24" y2="220" />
        {[0, max / 3, max * 2 / 3, max].map((tick) => {
          const y = 220 - (tick / max) * 188;
          return <g key={tick}><line className="chart-grid" x1="52" x2="730" y1={y} y2={y} /><text className="chart-tick" x="43" y={y + 3} textAnchor="end">{Number(tick.toPrecision(2))}</text></g>;
        })}
        {scored.map((variant, index) => {
          const x = 64 + (index / Math.max(scored.length - 1, 1)) * 650;
          const y = 220 - ((variant.embeddingDistance ?? 0) / max) * 188;
          return (
            <circle
              aria-label={`${variant.gene ?? "Unassigned"} ${variant.embeddingDistance?.toFixed(4)}`}
              className={variant.variantId === selectedVariantId ? "chart-point is-selected" : "chart-point"}
              cx={x} cy={y} key={variant.variantId} onClick={() => onSelectVariant(variant.variantId)}
              onKeyDown={(event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); onSelectVariant(variant.variantId); } }}
              r={variant.embeddingDistance === 0 ? 5 : 4} role="button" tabIndex={0}
            />
          );
        })}
        <text className="chart-axis-label" x="390" y="251" textAnchor="middle">SOURCE RECORD ORDER</text>
      </svg>
      <details className="chart-data"><summary>View score scatter data</summary>
        <table aria-label="Score scatter data"><thead><tr><th>Variant ID</th><th>Gene</th><th>Distance</th></tr></thead><tbody>{scored.map((item) => <tr key={item.variantId}><td>{item.variantId}</td><td>{item.gene}</td><td>{item.embeddingDistance?.toFixed(4)}</td></tr>)}</tbody></table>
      </details>
    </figure>
  );
}
