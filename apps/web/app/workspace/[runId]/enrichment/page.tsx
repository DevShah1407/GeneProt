import {EnrichmentPlot} from "@/components/charts/enrichment-plot";
import {AnalysisShell} from "@/components/workspace/analysis-shell";
import {RunUnavailable} from "@/components/workspace/run-unavailable";
import {StageUnavailable} from "@/components/workspace/stage-unavailable";
import {getEnrichment, getRun} from "@/lib/api";

export const metadata = {title: "Functional enrichment"};

export default async function EnrichmentPage({params}: {params: Promise<{runId: string}>}) {
  const {runId} = await params;
  const [runResult, enrichment] = await Promise.all([getRun(runId), getEnrichment(runId)]);
  if (!runResult.ok) return <RunUnavailable reason={runResult.reason} />;
  if (!enrichment) return <AnalysisShell run={runResult.run} section="04 / FUNCTION" title="Functional enrichment" description="Stage evidence is unavailable; this is not a zero-term result."><StageUnavailable run={runResult.run} stageKey="enrichment" /></AnalysisShell>;
  const outsideBoundary = enrichment.items.filter((term) => !term.isSignificant).length;
  const description = enrichment.items.length === 0 && runResult.run.sourceState === "live_run"
    ? runResult.run.counts.selectedGenes === 0
      ? "No scored gene passed selection. Enrichr was not queried; this is an empty result, not a service failure."
      : "Selected genes produced no recorded enrichment terms; inspect the stage status for service availability."
    : `${enrichment.items.length} recorded terms remain visible; ${outsideBoundary} ${outsideBoundary === 1 ? "is" : "are"} outside the adjusted-p significance boundary.`;
  return (
    <AnalysisShell run={runResult.run} section="04 / FUNCTION" title="Functional enrichment" description={description}>
      <EnrichmentPlot terms={enrichment.items} archived={runResult.run.sourceState === "archived_demo"} />
    </AnalysisShell>
  );
}
