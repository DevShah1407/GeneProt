export type EnrichmentTerm = {
  displayRank: number; library: string; term: string; goId: string; gene: string; overlap: string;
  rawP: number | null; adjustedP: number; combinedScore: number | null; isSignificant: boolean;
};

export function EnrichmentPlot({terms, archived = false}: {terms: EnrichmentTerm[]; archived?: boolean}) {
  if (terms.length === 0) return <div className="empty-evidence"><span className="eyebrow">Functional evidence / 0 terms</span><h2>No enrichment terms recorded</h2><p>This run has no terms to chart. An empty result does not establish absence of biological function. See the stage explanation above and the report for context.</p></div>;
  const max = Math.max(...terms.map((term) => term.combinedScore ?? 0), 1);
  return (
    <figure className="chart-figure enrichment-figure">
      <figcaption><span>05 / FUNCTION</span><strong>Functional enrichment</strong><small>{archived ? "Combined score · archived service output" : "Combined score · live analysis output"}</small></figcaption>
      <p className="chart-annotation">Significance boundary: adjusted p &lt; 0.05. Shape and text repeat the status encoding.</p>
      <svg role="img" aria-label="Functional enrichment combined scores" viewBox={`0 0 820 ${terms.length * 32 + 48}`}>
        {terms.map((term, index) => {
          const width = (term.combinedScore ?? 0) / max * 390;
          const className = `${term.isSignificant ? "term-significant" : "term-nonsignificant"}${term.combinedScore === null ? " term-unrecorded" : ""}`;
          return <g className={className} key={`${term.displayRank}-${term.term}`}>
            <text className="term-label" x="310" y={index * 32 + 29} textAnchor="end"><title>{term.term}</title>{term.term.length > 42 ? `${term.term.slice(0, 39)}…` : term.term}</text>
            {term.combinedScore === null ? <path className="unrecorded-mark" d={`M330 ${index * 32 + 24}h18`} /> : <rect height="13" width={Math.max(width, 2)} x="330" y={index * 32 + 18} />}
            <text className="rank-value" x={term.combinedScore === null ? 356 : 338 + width} y={index * 32 + 29}>{term.combinedScore === null ? "Not recorded" : term.combinedScore.toFixed(2)}</text>
            {!term.isSignificant ? <path className="nonsig-mark" d={`M742 ${index * 32 + 18}l10 10m0-10l-10 10`} /> : null}
          </g>;
        })}
      </svg>
      <details className="chart-data" open><summary>Enrichment data</summary><table aria-label="Enrichment data"><thead><tr><th>Rank</th><th>Term</th><th>Gene</th><th>Overlap</th><th>Adjusted p</th><th>Combined score</th><th>Status</th></tr></thead><tbody>{terms.map((term) => <tr key={`${term.displayRank}-${term.term}`}><td>{term.displayRank}</td><td>{term.term}</td><td>{term.gene}</td><td>{term.overlap}</td><td>{term.adjustedP.toPrecision(3)}</td><td>{term.combinedScore === null ? "Not recorded" : term.combinedScore.toFixed(3)}</td><td>{term.isSignificant ? "Significant" : "Not significant"}</td></tr>)}</tbody></table></details>
    </figure>
  );
}
