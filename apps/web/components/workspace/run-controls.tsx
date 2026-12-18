"use client";

import {useEffect, useState} from "react";
import {useRouter} from "next/navigation";

import type {SourceState} from "@/lib/api";

type ControlState = "idle" | "stopping" | "retrying" | "failed";

export function RunControls({
  runId,
  sourceState,
  status,
}: {
  runId: string;
  sourceState: SourceState;
  status: string;
}) {
  const [controlState, setControlState] = useState<ControlState>("idle");
  const router = useRouter();
  const [connectionLost, setConnectionLost] = useState(false);

  useEffect(() => {
    if (sourceState !== "live_run" || !["queued", "running", "cancelling"].includes(status)) return;
    const controller = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let previous = "";
    async function poll() {
      try {
        const response = await fetch(`/api/runs/${runId}`, {cache: "no-store", signal: controller.signal});
        if (!response.ok) throw new Error("Status unavailable");
        const run = await response.json() as {status: string; stages: unknown[]};
        if (controller.signal.aborted) return;
        setConnectionLost(false);
        const signature = JSON.stringify([run.status, run.stages]);
        if (signature !== previous) { previous = signature; router.refresh(); }
        if (!["queued", "running", "cancelling"].includes(run.status)) return;
      } catch {
        if (controller.signal.aborted) return;
        setConnectionLost(true);
      }
      timer = setTimeout(poll, 2000);
    }
    timer = setTimeout(poll, 2000);
    return () => { controller.abort(); clearTimeout(timer); };
  }, [runId, sourceState, status, router]);

  if (sourceState !== "live_run") {
    return <p className="immutable-note">Archived records are read-only.</p>;
  }

  async function act(action: "cancel" | "retry") {
    setControlState(action === "cancel" ? "stopping" : "retrying");
    try {
      const response = await fetch(`/api/runs/${runId}/${action}`, {method: "POST"});
      if (!response.ok) throw new Error("process control request failed");
      const payload = await response.json() as {state?: string};
      if (action === "retry" || payload.state === "cancelled_without_active_process") {
        setControlState("idle");
        router.refresh();
        return;
      }
      for (let poll = 0; poll < 120; poll += 1) {
        const runResponse = await fetch(`/api/runs/${runId}`, {cache: "no-store"});
        if (runResponse.ok) {
          const run = await runResponse.json() as {status: string};
          if (!["queued", "running", "cancelling"].includes(run.status)) {
            setControlState("idle");
            router.refresh();
            return;
          }
        }
        await new Promise((resolve) => setTimeout(resolve, 500));
      }
      throw new Error("timed out waiting for process termination");
    } catch {
      setControlState("failed");
    }
  }

  if (controlState === "stopping") {
    return (
      <p className="process-state" role="status">
        <span aria-hidden="true" /> Stopping analysis process…
      </p>
    );
  }
  if (controlState === "retrying") {
    return <p className="process-state" role="status">Re-queuing eligible stage…</p>;
  }
  if (controlState === "failed") {
    return <p className="control-error" role="alert">The process control request failed. The displayed run state was not changed.</p>;
  }
  if (["failed", "dependency_unavailable", "partial"].includes(status)) {
    return <button className="secondary-button" type="button" onClick={() => void act("retry")}>Retry eligible stage</button>;
  }
  if (["queued", "running", "cancelling"].includes(status)) {
    return <div><button className="danger-button" type="button" disabled={status === "cancelling"} onClick={() => void act("cancel")}>{status === "cancelling" ? "Stopping process…" : "Cancel analysis"}</button>{connectionLost ? <p role="status">Status connection interrupted. Retrying; last known state shown.</p> : null}</div>;
  }
  return <p className="immutable-note">No process action is available.</p>;
}
