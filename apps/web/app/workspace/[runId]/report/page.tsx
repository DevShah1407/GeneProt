import Link from "next/link";

import {BrandLockup} from "@/components/brand-mark";
import {DemoInputLimitation} from "@/components/workspace/demo-input-limitation";
import {RunUnavailable} from "@/components/workspace/run-unavailable";
import {getEnrichment, getInteractions, getRun, getVariants} from "@/lib/api";

export const metadata = {title: "Research report"};

export default async function ReportPage({params}: {params: Promise<{runId: string}>}) {
  const {runId} = await params;
  const variantQuery = new URLSearchParams({page: "1", page_size: "100", sort: "source", subset: "complete"});
  const [runResult, variantsResult, enrichment, interactions] = await Promise.all([
    getRun(runId),
    getVariants(runId, variantQuery),
    getEnrichment(runId),
    getInteractions(runId),
  ]);

  if (!runResult.ok) {
    return <RunUnavailable reason={runResult.reason} />;
  }

  const run = runResult.run;
  const archived = run.sourceState === "archived_demo";
  const variants = variantsResult.ok ? variantsResult.page.items : [];
  const rankedVariants = variants
    .filter((variant) => variant.embeddingDistance !== null)
    .sort((left, right) => (right.embeddingDistance ?? 0) - (left.embeddingDistance ?? 0));
  const significantTerms = enrichment?.items.filter((term) => term.isSignificant) ?? [];
  const stageCompleted = (key: string) => archived || run.stages.some((stage) => stage.key === key && stage.status === "completed");
  const stageCount = (key: string, count: number) => stageCompleted(key) ? String(count) : "—";

  return (
    <main id="main-content" className="report-page">
      <header className="report-toolbar">
        <Link className="brand-link" href="/"><BrandLockup /></Link>
        <nav aria-label="Report actions">
          <Link href={`/workspace/${runId}`}>Evidence register</Link>
          {run.artifacts.find((artifact) => artifact.logicalName === "mutation-context-archive") ? <a href={run.artifacts.find((artifact) => artifact.logicalName === "mutation-context-archive")!.downloadUrl}>Mutation matrices &amp; plots ↓</a> : null}
          {variantsResult.ok ? <a href={`/api/runs/${runId}/exports/variants.csv`}>Variants CSV ↓</a> : <span aria-disabled="true">Variants CSV unavailable</span>}
          {enrichment ? <a href={`/api/runs/${runId}/exports/enrichment.csv`}>Enrichment CSV ↓</a> : <span aria-disabled="true">Enrichment CSV unavailable</span>}
          {interactions ? <a href={`/api/runs/${runId}/exports/integrated.csv`}>Integrated CSV ↓</a> : <span aria-disabled="true">Integrated CSV unavailable</span>}
          {stageCompleted("report") ? <a href={`/api/runs/${runId}/report.html?download=1`} download={`${run.sampleId ?? runId}_report.html`}>Report HTML ↓</a> : <span aria-disabled="true">Report HTML unavailable</span>}
          {stageCompleted("report") ? <a href={`/api/runs/${runId}/report.html`} target="_blank">Print view ↗</a> : <span aria-disabled="true">Print view unavailable</span>}
        </nav>
      </header>

      <article className="report-sheet">
        <div className="report-kicker">
          <span>NEW GENEPROT APPLICATION REPORT</span>
          <span>{archived ? "ARCHIVED DEMONSTRATION" : "LIVE ANALYSIS"}</span>
        </div>
        <header className="report-title">
          <div>
            <p className="eyebrow">Provisional research output</p>
            <h1>{run.displayName}</h1>
            <p>Traceable review of variant annotation, embedding-distance ranking, enrichment, and recorded interaction evidence.</p>
          </div>
          <dl>
            <div><dt>Accession</dt><dd>{run.id}</dd></div>
            <div><dt>Selected sample</dt><dd>{run.sampleId ?? "Not recorded"}</dd></div>
            <div><dt>Source state</dt><dd>{archived ? "Archived demonstration" : "Live analysis"}</dd></div>
            <div><dt>Assembly</dt><dd>{run.detectedAssembly ?? run.declaredAssembly ?? "Unresolved"}</dd></div>
            <div><dt>Status</dt><dd>{run.status.replaceAll("_", " ")}</dd></div>
          </dl>
        </header>

        <aside className="report-boundary">
          <strong>Interpretation boundary</strong>
          <p>This report is provisional and not diagnostic. It does not establish pathogenicity, treatment response, or clinical actionability. Interaction names are recorded evidence, not recommendations.</p>
        </aside>
        {!archived && (run.scientificProfile === "notebook-v2-compat" || run.scientificProfile === "sigprofiler-grch38-edccbea6b") ? (
          <aside className="report-boundary compatibility-warning" role="note">
            <strong>Scientific compatibility warning</strong>
            <p>This live report deliberately preserves the original Carbon coordinate defect and reference-build conflict. No scientific correction or liftover has been applied.{run.scientificProfile === "sigprofiler-grch38-edccbea6b" ? " Mutation context uses a pinned SigProfiler development commit; the notebook retained no raw matrices for exact historical comparison." : ""}</p>
          </aside>
        ) : null}
        {!archived && run.scientificProfile === "research-grch38-v1" ? <aside className="report-boundary compatibility-warning" role="note">
          <strong>Corrected research profile · provisional</strong>
          <p>GRCh38 REF alleles were checked and Carbon coordinates corrected relative to the notebook. Scores are not notebook-compatible. Mutation context uses a pinned SigProfiler development commit; germline spectra are not somatic signatures. No clinical or predictive validity is established.</p>
        </aside> : null}

        <section className="report-section">
          <div className="report-section-heading"><span>01</span><div><p className="eyebrow">Denominator lineage</p><h2>What remained at each stage</h2></div></div>
          <div className="report-denominators">
            <div><strong>{run.counts.inputRecords}</strong><span>input records</span></div>
            <div><strong>{stageCount("carbon", run.counts.scoredSnvs)}</strong><span>scored SNVs</span></div>
            <div><strong>{stageCount("enrichment", run.counts.selectedGenes)}</strong><span>selected genes</span></div>
            <div><strong>{stageCount("enrichment", run.counts.goLinkedRows)}</strong><span>GO-linked rows</span></div>
            <div><strong>{stageCount("interactions", run.counts.dgidbMatchedGenes)}</strong><span>matched genes</span></div>
          </div>
          <p className="report-note">These are changing computational denominators, not escalating levels of scientific confidence.</p>
        </section>

        <section className="report-section report-grid">
          <div>
            <div className="report-section-heading"><span>02</span><div><p className="eyebrow">Variant evidence</p><h2>Highest recorded distances</h2></div></div>
            {variantsResult.ok ? (
              <table>
                <thead><tr><th>Gene</th><th>Change</th><th>Impact</th><th>Distance</th></tr></thead>
                <tbody>{rankedVariants.slice(0, 6).map((variant) => (
                  <tr key={variant.variantId}><td>{variant.gene ?? "Not recorded"}</td><td>{variant.proteinChange ?? `${variant.chrom}:${variant.position}`}</td><td>{variant.impact ?? "Not recorded"}</td><td>{variant.embeddingDistance?.toFixed(4) ?? "Not scored"}</td></tr>
                ))}</tbody>
              </table>
            ) : <p className="report-unavailable">Variant evidence unavailable. No archived rows were substituted.</p>}
          </div>
          <div>
            <div className="report-section-heading"><span>03</span><div><p className="eyebrow">Functional evidence</p><h2>Enrichment summary</h2></div></div>
            {enrichment ? (
              <>
                <p><strong>{significantTerms.length}</strong> of {enrichment.items.length} recorded terms meet the adjusted-p boundary{archived ? " in the archived output" : ""}.</p>
                <ol className="report-term-list">{enrichment.items.slice(0, 5).map((term) => <li key={`${term.library}-${term.displayRank}`}><span>{term.term}</span><small>{term.gene} · adjusted p {term.adjustedP.toPrecision(3)}</small></li>)}</ol>
              </>
            ) : <p className="report-unavailable">Enrichment evidence unavailable. No demonstration terms were substituted.</p>}
          </div>
        </section>

        <section className="report-section report-grid">
          <div>
            <div className="report-section-heading"><span>04</span><div><p className="eyebrow">Interaction evidence</p><h2>Recorded matches</h2></div></div>
            {interactions ? (
              <>
                <p>{interactions.matchedGenes.length} genes{interactions.matchedGenes.length ? ` (${interactions.matchedGenes.join(", ")})` : ""} matched {interactions.recordedInteractionCount} recorded interaction rows.</p>
                {interactions.displayedResults.map((result) => <div className="report-interaction" key={result.gene}><strong>{result.gene}</strong><p>{result.drugNames.join(", ")}</p><small>{result.aggregatedInteractionType}</small></div>)}
              </>
            ) : <p className="report-unavailable">Interaction evidence unavailable. No archived matches were substituted.</p>}
          </div>
          <div>
            <div className="report-section-heading"><span>05</span><div><p className="eyebrow">Provenance</p><h2>Source and limits</h2></div></div>
            <dl className="report-provenance">
              <div><dt>Scientific profile</dt><dd>{run.scientificProfile}</dd></div>
              <div><dt>Record state</dt><dd>Provisional</dd></div>
              <div><dt>Artifacts</dt><dd>{run.artifacts.length} registered</dd></div>
            </dl>
            {run.knownIssues.length > 0 || archived ? <ul className="report-limitations">
              {archived ? <DemoInputLimitation runId={runId} /> : null}
              {run.knownIssues.map((issue) => <li key={issue}>{issue}</li>)}
            </ul> : <p>No additional limitations were recorded for this run.</p>}
          </div>
        </section>

        <footer className="report-footer">
          <p>{archived ? "Generated from the preserved archived record; original calculations and archived artifacts remain unchanged." : "Generated from this live run only; no demonstration evidence has been substituted."}</p>
          <Link href="/research">Read the complete Research &amp; Methods record →</Link>
        </footer>
      </article>
    </main>
  );
}
