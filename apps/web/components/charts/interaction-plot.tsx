export type InteractionSummary = {
  sourceState: string; provisional: boolean; matchedGenes: string[]; recordedInteractionCount: number;
  rawRecordsAvailable: boolean; rawRecordsUnavailableReason: string | null;
  displayedResults: Array<{gene: string; embeddingDistance: number; drugNames: string[]; aggregatedInteractionType: string}>;
};

export function InteractionPlot({summary}: {summary: InteractionSummary}) {
  if (summary.displayedResults.length === 0) return <div className="empty-evidence"><span className="eyebrow">Interaction evidence / {summary.recordedInteractionCount} records</span><h2>{summary.recordedInteractionCount === 0 ? "No interaction records returned" : "No interaction display names retained"}</h2><p>No gene–drug network is drawn. This is not evidence that no biological interactions exist; consult the stage explanation and report.</p></div>;
  const displayedCount = summary.displayedResults.reduce((total, item) => total + item.drugNames.length, 0);
  const rowHeights = summary.displayedResults.map((result) => Math.max(170, Math.ceil(result.drugNames.length / 3) * 64 + 70));
  const height = 30 + rowHeights.reduce((sum, value) => sum + value, 0);
  const rows = summary.displayedResults.map((result, index) => ({...result, y: 110 + rowHeights.slice(0, index).reduce((sum, value) => sum + value, 0)}));
  return (
    <figure className="chart-figure interaction-figure">
      <figcaption><span>06 / INTERACTION</span><strong>Gene–drug interaction register</strong><small>{summary.matchedGenes.length} matched genes · provisional</small></figcaption>
      <div className="interaction-totals"><strong>{summary.recordedInteractionCount} recorded interaction records</strong><span>{displayedCount} retained display names</span></div>
      <svg role="img" aria-label="Gene and retained drug-name interactions" viewBox={`0 0 820 ${height}`}>
        {rows.map((result) => {
          const geneY = result.y;
          return <g key={result.gene}>
            <rect className="gene-node" height="44" width="110" x="34" y={geneY - 22} />
            <text className="gene-node-label" x="89" y={geneY + 4} textAnchor="middle">{result.gene}</text>
            {result.drugNames.map((drug, drugIndex) => {
              const x = 250 + (drugIndex % 3) * 175;
              const y = geneY - 48 + Math.floor(drugIndex / 3) * 64;
              return <g key={`${result.gene}-${drug}`}><title>{drug}</title><line className="interaction-edge" x1="144" x2={x} y1={geneY} y2={y} /><rect className="drug-node" height="30" width="140" x={x} y={y - 15} /><text className="drug-node-label" x={x + 70} y={y + 4} textAnchor="middle">{drug.length > 19 ? `${drug.slice(0, 16)}…` : drug}</text></g>;
            })}
          </g>;
        })}
      </svg>
      {!summary.rawRecordsAvailable ? <p className="raw-warning">{summary.rawRecordsUnavailableReason}</p> : null}
      <details className="chart-data" open><summary>Interaction evidence data</summary><table aria-label="Interaction evidence data"><thead><tr><th>Gene</th><th>Distance</th><th>Retained names</th><th>Type</th></tr></thead><tbody>{summary.displayedResults.map((item) => <tr key={item.gene}><td>{item.gene}</td><td>{item.embeddingDistance.toFixed(4)}</td><td>{item.drugNames.join(", ")}</td><td>{item.aggregatedInteractionType}</td></tr>)}</tbody></table></details>
    </figure>
  );
}
