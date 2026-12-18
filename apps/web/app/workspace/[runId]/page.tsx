import Link from "next/link";

import {BrandLockup} from "@/components/brand-mark";
import {EvidenceDrawer} from "@/components/workspace/evidence-drawer";
import {DemoInputLimitation} from "@/components/workspace/demo-input-limitation";
import {RunControls} from "@/components/workspace/run-controls";
import {StageRail} from "@/components/workspace/stage-rail";
import {UploadForm} from "@/components/workspace/upload-form";
import {VariantTable} from "@/components/workspace/variant-table";
import {RunUnavailable} from "@/components/workspace/run-unavailable";
import {getRun, getVariants} from "@/lib/api";
import {parseRunQuery, toVariantSearch, withRunQuery} from "@/lib/run-state";

export const metadata = {title: "Evidence register"};

type WorkspaceProps = {
  params: Promise<{runId: string}>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
};

export default async function WorkspacePage({params, searchParams}: WorkspaceProps) {
  const [{runId}, rawQuery] = await Promise.all([params, searchParams]);
  const query = parseRunQuery(rawQuery);
  const [runResult, variantsResult] = await Promise.all([
    getRun(runId),
    getVariants(runId, toVariantSearch(query)),
  ]);

  if (!runResult.ok) {
    return <RunUnavailable reason={runResult.reason} />;
  }

  const run = runResult.run;
  const archived = run.sourceState === "archived_demo";
  const stageCompleted = (key: string) => archived || run.stages.some((stage) => stage.key === key && stage.status === "completed");
  const joinStatus = run.stages.find((stage) => stage.key === "join")?.status ?? "unavailable";
  const selected = variantsResult.ok
    ? variantsResult.page.items.find((item) => item.variantId === query.variant)
    : undefined;

  return (
    <main id="main-content" className="workspace-shell">
      <aside className="workspace-register">
        <Link className="brand-link" href="/"><BrandLockup /></Link>
        <div className="register-run">
          <span className="rail-title">Accession</span>
          <strong>{run.displayName}</strong>
          <small>{run.sampleId ?? "Sample identifier unavailable"}</small>
        </div>
        <StageRail stages={run.stages} />
        <div className="register-foot">
          <UploadForm />
          <Link href="/research">Research &amp; Methods</Link>
        </div>
      </aside>

      <section className="workspace-main">
        <header className="run-strip">
          <div className={`source-banner source-${run.sourceState}`}>
            <span aria-hidden="true" />
            <div>
              <strong>{archived ? "Archived demonstration data" : "Live analysis run"}</strong>
              <small>{archived ? "Original calculations preserved · read-only" : "Run-scoped evidence · local Python worker"}</small>
            </div>
          </div>
          <div className="run-status">
            <span>RUN STATUS</span>
            <strong>{run.status.replaceAll("_", " ")}</strong>
          </div>
          <RunControls runId={run.id} sourceState={run.sourceState} status={run.status} />
        </header>

        <div className="workspace-titlebar">
          <div>
            <p className="eyebrow">Provisional research output</p>
            <h1>Variant evidence register</h1>
          </div>
          <nav aria-label="Workspace views">
            <Link aria-current={query.view === "overview" ? "page" : undefined} href={withRunQuery(runId, {...query, view: "overview"})}>Overview</Link>
            <Link aria-current={query.view === "variants" ? "page" : undefined} href={withRunQuery(runId, {...query, view: "variants"})}>Variants</Link>
            <Link href={`/workspace/${runId}/mutation-context`}>Landscape</Link>
            <Link href={`/workspace/${runId}/enrichment`}>Enrichment</Link>
            <Link href={`/workspace/${runId}/interactions`}>Interactions</Link>
            <Link href={`/workspace/${runId}/report`}>Report</Link>
          </nav>
        </div>

        <div className="run-facts">
          <div><span>Source</span><strong>{archived ? "Archived" : "Live"}</strong></div>
          <div><span>Scientific profile</span><strong>{run.scientificProfile}</strong></div>
          <div><span>Assembly</span><strong>{run.detectedAssembly ?? run.declaredAssembly ?? "Unresolved"}</strong></div>
          <div><span>Record state</span><strong>Provisional</strong></div>
        </div>

        {!archived && (run.scientificProfile === "notebook-v2-compat" || run.scientificProfile === "sigprofiler-grch38-edccbea6b") ? (
          <aside className="compatibility-warning workspace-compatibility-warning" role="note">
            <strong>Scientific compatibility warning</strong>
            <p>This live run preserves the original Carbon coordinate defect and reference-build conflict. No scientific correction or liftover has been applied.{run.scientificProfile === "sigprofiler-grch38-edccbea6b" ? " Its mutation-context stage uses a pinned SigProfiler development commit, not the original notebook release." : ""}</p>
          </aside>
        ) : null}
        {!archived && run.scientificProfile === "research-grch38-v1" ? <aside className="compatibility-warning workspace-compatibility-warning" role="note">
          <strong>Corrected research profile · provisional</strong>
          <p>Selected REF alleles were checked against GRCh38. Carbon coordinates are corrected relative to the notebook, so scores are not notebook-compatible. SigProfiler uses a pinned development commit. No clinical or predictive validity is established.</p>
        </aside> : null}

        {run.knownIssues.length > 0 || archived ? (
          <details className="known-issues">
            <summary>{archived ? "Limitations and provenance" : `${run.knownIssues.length} recorded scientific limitation${run.knownIssues.length === 1 ? "" : "s"}`}</summary>
            <ul>
              {archived ? <DemoInputLimitation runId={runId} /> : null}
              {run.knownIssues.map((issue) => <li key={issue}>{issue}</li>)}
            </ul>
          </details>
        ) : null}

        <div className={`evidence-workbench${variantsResult.ok ? "" : " evidence-workbench-unavailable"}`}>
          <section className="results-panel" aria-labelledby="results-heading">
            <div className="results-heading">
              <div>
                <span className="eyebrow">Complete table default</span>
                <h2 id="results-heading">Complete record set</h2>
                <p>{variantsResult.ok ? `${variantsResult.page.total} records · insertions and exclusions remain visible` : "Results not yet available · no demonstration rows substituted"}</p>
              </div>
              <div className="denominator-thread" aria-label="Denominator lineage">
                <span>{run.counts.inputRecords} input</span><i aria-hidden="true" />
                <span>{stageCompleted("carbon") ? `${run.counts.scoredSnvs} scored` : "Scoring not run"}</span><i aria-hidden="true" />
                <span>{stageCompleted("enrichment") ? `${run.counts.selectedGenes} selected` : "Selection not complete"}</span>
              </div>
            </div>

            {variantsResult.ok ? <form className="variant-filters" method="get">
              <label><span>Find gene or coordinate</span><input name="q" defaultValue={query.q} placeholder="e.g. IDH1" /></label>
              <label><span>Impact</span><select name="impact" defaultValue={query.impact ?? ""}><option value="">All</option><option>HIGH</option><option>MODERATE</option><option>LOW</option><option>MODIFIER</option></select></label>
              <label><span>Subset</span><select name="subset" defaultValue={query.subset}><option value="complete">Complete record set</option><option value="legacy">Legacy subset</option></select></label>
              <label><span>Sort</span><select name="sort" defaultValue={query.sort}><option value="score_desc">Score ↓</option><option value="score_asc">Score ↑</option><option value="source">Source order</option><option value="gene">Gene</option><option value="position">Position</option></select></label>
              <button className="filter-button" type="submit">Apply</button>
            </form> : null}

            {variantsResult.ok ? (
              <VariantTable runId={runId} result={variantsResult.page} query={query} />
            ) : (
              <div className="results-unavailable" role="status">
                <strong>Variant results unavailable</strong>
                <p>{archived
                  ? "The API did not return the archived records."
                  : `The evidence join has not completed (${joinStatus.replaceAll("_", " ")}). No archived rows were inserted.`}</p>
              </div>
            )}
          </section>
          {variantsResult.ok ? <EvidenceDrawer variant={selected} /> : null}
        </div>
      </section>
    </main>
  );
}
