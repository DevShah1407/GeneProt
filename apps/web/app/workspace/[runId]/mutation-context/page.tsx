import Link from "next/link";

import {ConnectedVariantCharts} from "@/components/charts/connected-variant-charts";
import {AnalysisShell} from "@/components/workspace/analysis-shell";
import {RunUnavailable} from "@/components/workspace/run-unavailable";
import {StageUnavailable} from "@/components/workspace/stage-unavailable";
import {getRun, getVariants} from "@/lib/api";

export const metadata = {title: "Variant landscape"};

export default async function MutationContextPage({params, searchParams}: {
  params: Promise<{runId: string}>;
  searchParams: Promise<{variant?: string; page?: string}>;
}) {
  const [{runId}, query] = await Promise.all([params, searchParams]);
  const page = query.page && /^[1-9]\d{0,2}$/.test(query.page) ? query.page : "1";
  const variantQuery = new URLSearchParams({page, page_size: "100", subset: "complete", sort: "source"});
  const [runResult, variantsResult] = await Promise.all([getRun(runId), getVariants(runId, variantQuery)]);
  if (!runResult.ok) return <RunUnavailable reason={runResult.reason} />;
  const mutationArtifacts = runResult.run.artifacts.filter((artifact) => artifact.stageKey === "mutation_context" && (
    artifact.logicalName === "mutation-context-archive" || artifact.logicalName === "mutation-context-diagnostics" ||
    artifact.logicalName.startsWith("mutation-matrix-") || artifact.logicalName.startsWith("mutation-plot-")
  ));
  const featuredArtifacts = mutationArtifacts.filter((artifact) => artifact.logicalName === "mutation-context-archive" ||
    artifact.logicalName === "mutation-context-diagnostics" || artifact.logicalName.endsWith(".sbs384") ||
    artifact.logicalName.includes("sbs_384_plots"));
  return (
    <AnalysisShell run={runResult.run} section="03 / LANDSCAPE" title="Variant landscape" description="Four connected views retain source-record identity while exposing score, rank, chromosome, and substitution structure.">
      {["sigprofiler-grch38-edccbea6b", "research-grch38-v1"].includes(runResult.run.scientificProfile) ? <section className="mutation-evidence" aria-label="Run-scoped mutation-context evidence">
        <p className="eyebrow">Mutation-context stage · this run only</p>
        <h2>GRCh38 matrices, plots &amp; diagnostics</h2>
        <p>SigProfilerMatrixGenerator development commit edccbea6b35a97da8890139e41281ecefb411536. The notebook retained no raw matrices for an exact historical comparison.</p>
        {mutationArtifacts.length ? <>
          <ul>{featuredArtifacts.map((artifact) => <li key={artifact.id}><a href={artifact.downloadUrl}>{artifact.logicalName.replaceAll("-", " ")} ↓</a> <small>SHA-256 {artifact.sha256.slice(0, 16)}…</small></li>)}</ul>
          <details><summary>Browse all {mutationArtifacts.length} registered mutation-context downloads</summary>
            <ul>{mutationArtifacts.filter((artifact) => !featuredArtifacts.includes(artifact)).map((artifact) => <li key={artifact.id}><a href={artifact.downloadUrl}>{artifact.logicalName.replaceAll("-", " ")} ↓</a> <small>SHA-256 {artifact.sha256.slice(0, 16)}…</small></li>)}</ul>
          </details>
        </> : <StageUnavailable run={runResult.run} stageKey="mutation_context" />}
      </section> : null}
      {variantsResult.ok ? <>
        {variantsResult.page.pages > 1 ? <nav className="table-pagination" aria-label="Landscape pages">
          <span>Page {variantsResult.page.page} of {variantsResult.page.pages} · {variantsResult.page.items.length} of {variantsResult.page.total} variants in these charts</span>
          <div>
            {variantsResult.page.page > 1 ? <Link href={`?page=${variantsResult.page.page - 1}`}>Previous</Link> : null}
            {variantsResult.page.page < variantsResult.page.pages ? <Link href={`?page=${variantsResult.page.page + 1}`}>Next</Link> : null}
          </div>
        </nav> : null}
        <ConnectedVariantCharts variants={variantsResult.page.items} initialVariantId={query.variant} selectionCutoff={runResult.run.sourceState === "archived_demo" ? 2.6449 : undefined} />
      </> : <p className="analysis-unavailable">Joined variant charts are unavailable for this run. Independently completed mutation-context artifacts remain above; no archived variants were substituted.</p>}
    </AnalysisShell>
  );
}
