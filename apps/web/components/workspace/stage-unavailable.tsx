import Link from "next/link";
import type {RunSummary} from "@/lib/api";

export function StageUnavailable({run, stageKey}: {run: RunSummary; stageKey: string}) {
  const stage = run.stages.find((item) => item.key === stageKey);
  return <section className="empty-evidence" role="status">
    <span className="eyebrow">{stageKey.replaceAll("_", " ")} / {stage?.status.replaceAll("_", " ") ?? "unavailable"}</span>
    <h2>Evidence is not available</h2>
    <p>{stage?.status === "completed" ? "The saved stage completed, but its evidence could not be retrieved. This is a retrieval failure, not an empty scientific result." : "This stage has not produced a completed result. No archived evidence has been substituted."}</p>
    {stage?.failureCode ? <p>Failure code: <code>{stage.failureCode}</code></p> : null}
    <Link href={`/workspace/${run.id}`}>Review stage status and recovery options →</Link>
  </section>;
}
