import {act, fireEvent, render, screen, waitFor} from "@testing-library/react";
import {useRouter} from "next/navigation";
import {afterEach, describe, expect, it, vi} from "vitest";
import {VariantTable} from "@/components/workspace/variant-table";
import {UploadForm} from "@/components/workspace/upload-form";
import {RunControls} from "@/components/workspace/run-controls";
import {EnrichmentPlot} from "@/components/charts/enrichment-plot";
import {InteractionPlot} from "@/components/charts/interaction-plot";
import {getRun} from "@/lib/api";
import {parseRunQuery} from "@/lib/run-state";
import {StageUnavailable} from "@/components/workspace/stage-unavailable";
import type {RunSummary} from "@/lib/api";
import MutationContextPage from "@/app/workspace/[runId]/mutation-context/page";

afterEach(() => vi.useRealTimers());

describe("release audit regressions (API responses are mocks)", () => {
  it("makes records 51–64 reachable without dropping filters", () => {
    render(<VariantTable runId="run-64" query={parseRunQuery({view: "variants", impact: "MODIFIER"})}
      result={{items: [], page: 1, pageSize: 50, total: 64, pages: 2, subset: "complete"}} />);
    expect(screen.getByRole("link", {name: /next page/i})).toHaveAttribute("href", "/workspace/run-64/variants?impact=MODIFIER&page=2");
  });

  it("omits a blank sample and retains inputs when validation fails", async () => {
    let submitted: FormData | undefined;
    vi.stubGlobal("fetch", vi.fn(async (_url, options) => {
      submitted = options.body;
      return new Response(JSON.stringify({detail: {message: "REF mismatch", lineNumber: 7}}), {status: 422});
    }));
    const {container} = render(<UploadForm />);
    fireEvent.click(screen.getByText("Start live analysis"));
    fireEvent.change(screen.getByLabelText("Selected sample"), {target: {value: "  "}});
    fireEvent.submit(container.querySelector("form")!);
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("REF mismatch"));
    expect(submitted?.has("sample_id")).toBe(false);
    expect(screen.getByLabelText("Selected sample")).toHaveValue("  ");
    expect(screen.getByRole("alert")).toHaveTextContent(/line 7/i);
  });

  it("refreshes a running view when persisted stage status changes", async () => {
    vi.useFakeTimers();
    const refresh = vi.fn();
    vi.mocked(useRouter).mockReturnValue({refresh} as unknown as ReturnType<typeof useRouter>);
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({status: "completed", stages: []}), {status: 200})));
    const {unmount} = render(<RunControls runId="running" status="running" sourceState="live_run" />);
    await act(async () => vi.advanceTimersByTimeAsync(2500));
    expect(refresh).toHaveBeenCalled();
    unmount();
  });

  it("announces an unavailable benchmark file as an error, not progress", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(null, {status: 404})));
    render(<UploadForm />);
    fireEvent.click(screen.getByText("Start live analysis"));
    fireEvent.click(screen.getByRole("button", {name: "Analyze HG002 benchmark VCF"}));
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("No run was created"));
  });

  it("distinguishes a missing run from an unavailable API", async () => {
    vi.stubGlobal("fetch", vi.fn().mockResolvedValueOnce(new Response(null, {status: 404})).mockRejectedValueOnce(new Error("offline")));
    expect(await getRun("missing")).toEqual({ok: false, reason: "not_found"});
    expect(await getRun("offline")).toEqual({ok: false, reason: "unavailable"});
  });

  it("does not draw empty downstream charts", () => {
    render(<EnrichmentPlot terms={[]} />);
    render(<InteractionPlot summary={{sourceState: "live_run", provisional: true, matchedGenes: [], recordedInteractionCount: 0, displayedResults: [], rawRecordsAvailable: true, rawRecordsUnavailableReason: null}} />);
    expect(screen.queryByRole("img")).not.toBeInTheDocument();
    expect(screen.getByText(/no enrichment terms recorded/i)).toBeVisible();
    expect(screen.getByText(/no interaction records returned/i)).toBeVisible();
  });

  it("keeps failure recovery distinct from empty scientific output", () => {
    render(<StageUnavailable run={{id: "service-failed", stages: [{key: "enrichment", status: "dependency_unavailable", failureCode: "enrichr_http_error"}]} as RunSummary} stageKey="enrichment" />);
    expect(screen.getByRole("status")).toHaveTextContent("dependency unavailable");
    expect(screen.getByRole("status")).toHaveTextContent("enrichr_http_error");
    expect(screen.getByRole("link", {name: /recovery options/i})).toHaveAttribute("href", "/workspace/service-failed");
    expect(screen.queryByText(/no enrichment terms recorded/i)).not.toBeInTheDocument();
  });

  it("does not label unavailable mutation context as verified evidence", async () => {
    vi.stubGlobal("fetch", vi.fn(async (input) => String(input).includes("/variants")
      ? new Response(null, {status: 409})
      : new Response(JSON.stringify({id: "context-unavailable", sourceState: "live_run", status: "partial", scientificProfile: "research-grch38-v1", knownIssues: [], artifacts: [], stages: [{key: "mutation_context", status: "dependency_unavailable", failureCode: "reference_unavailable"}]}), {status: 200})));
    render(await MutationContextPage({params: Promise.resolve({runId: "context-unavailable"}), searchParams: Promise.resolve({})}));
    expect(screen.queryByText(/verified mutation-context evidence/i)).not.toBeInTheDocument();
    expect(screen.getByRole("status")).toHaveTextContent("reference_unavailable");
  });
});
