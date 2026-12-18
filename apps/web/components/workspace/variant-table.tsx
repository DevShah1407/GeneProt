import Link from "next/link";

import type {VariantPage} from "@/lib/api";
import {type RunQuery, withRunQuery} from "@/lib/run-state";

function score(value: number | null): string {
  return value === null ? "Not scored" : value.toFixed(4);
}

export function VariantTable({runId, result, query}: {runId: string; result: VariantPage; query: RunQuery}) {
  return (
    <div>
      <nav className="table-pagination" aria-label="Variant pages">
        <span>{result.total === 0 ? "0 records" : `Page ${result.page} of ${result.pages} · ${result.total} records`}</span>
        <div>
          {result.page > 1 ? <Link href={withRunQuery(runId, {...query, page: result.page - 1})}>← Previous page</Link> : null}
          {result.page < result.pages ? <Link href={withRunQuery(runId, {...query, page: result.page + 1})}>Next page →</Link> : null}
        </div>
      </nav>
    <div className="table-frame" role="region" aria-label="Scrollable variant evidence" tabIndex={0}>
      <table aria-label="Variant evidence">
        <thead>
          <tr>
            <th scope="col">Record</th>
            <th scope="col">Gene / change</th>
            <th scope="col">Impact</th>
            <th scope="col">Embedding distance</th>
            <th scope="col">Rank</th>
            <th scope="col">Evidence state</th>
          </tr>
        </thead>
        <tbody>
          {result.items.map((variant) => {
            const selected = query.variant === variant.variantId;
            return (
              <tr className={selected ? "is-selected" : ""} key={variant.variantId}>
                <td>
                  <Link href={withRunQuery(runId, {...query, variant: variant.variantId})}>
                    chr{variant.chrom}:{variant.position.toLocaleString("en-US")}
                  </Link>
                  <small>{variant.ref} → {variant.alt}</small>
                </td>
                <td><strong>{variant.gene ?? "Unassigned"}</strong><small>{variant.proteinChange ?? variant.variantType}</small></td>
                <td><span className={`impact impact-${variant.impact?.toLowerCase() ?? "none"}`}>{variant.impact ?? "Not assigned"}</span></td>
                <td className={variant.embeddingDistance === null ? "value-null" : "value-number"}>{score(variant.embeddingDistance)}</td>
                <td>{variant.scoreRank === null ? "—" : variant.scoreRank}</td>
                <td>{variant.legacySubset ? "Legacy subset" : variant.scored ? "Complete set" : "Deferred"}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {result.items.length === 0 ? <div className="empty-table">No records match the current filters.</div> : null}
    </div>
    </div>
  );
}
