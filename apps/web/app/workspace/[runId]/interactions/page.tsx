import {InteractionPlot} from "@/components/charts/interaction-plot";
import {AnalysisShell} from "@/components/workspace/analysis-shell";
import {RunUnavailable} from "@/components/workspace/run-unavailable";
import {StageUnavailable} from "@/components/workspace/stage-unavailable";
import {getInteractions, getRun} from "@/lib/api";

export const metadata = {title: "Interaction evidence"};

export default async function InteractionsPage({params}: {params: Promise<{runId: string}>}) {
  const {runId} = await params;
  const [runResult, interactions] = await Promise.all([getRun(runId), getInteractions(runId)]);
  if (!runResult.ok) return <RunUnavailable reason={runResult.reason} />;
  if (!interactions) return <AnalysisShell run={runResult.run} section="05 / INTERACTION" title="Interaction evidence" description="Stage evidence is unavailable; this is not a zero-interaction result."><StageUnavailable run={runResult.run} stageKey="interactions" /></AnalysisShell>;
  const description = runResult.run.sourceState === "archived_demo"
    ? "The display distinguishes the notebook’s recorded interaction count from the retained names that can still be inspected."
    : runResult.run.counts.goLinkedRows === 0
      ? "No GO-linked genes reached this stage. DGIdb was not queried; zero interactions are a valid empty result."
      : "The display distinguishes live DGIdb interaction records from the names retained in this run's summary.";
  return (
    <AnalysisShell run={runResult.run} section="05 / INTERACTION" title="Interaction evidence" description={description}>
      <InteractionPlot summary={interactions} />
    </AnalysisShell>
  );
}
