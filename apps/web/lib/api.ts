export type SourceState = "archived_demo" | "live_run" | "test_fixture";

export interface RunCounts {
  inputRecords: number;
  annotatedRecords: number;
  scoredSnvs: number;
  unscoredInsertions: number;
  selectedGenes: number;
  goLinkedRows: number;
  dgidbMatchedGenes: number;
  dgidbInteractionRecords: number;
}

export interface RunStage {
  key: string;
  status: string;
  attemptCount: number;
  message: string | null;
  failureCode: string | null;
  startedAt: string | null;
  completedAt: string | null;
}

export interface RunArtifact {
  id: string;
  stageKey: string;
  logicalName: string;
  mimeType: string;
  sizeBytes: number;
  sha256: string;
  sourceState: SourceState;
  downloadUrl: string;
}

export interface RunSummary {
  id: string;
  sourceState: SourceState;
  status: string;
  sampleId: string | null;
  displayName: string;
  declaredAssembly?: string | null;
  detectedAssembly?: string | null;
  scientificProfile: string;
  provisional: true;
  counts: RunCounts;
  stages: RunStage[];
  knownIssues: string[];
  artifacts: RunArtifact[];
}

export type RunResult =
  | {ok: true; run: RunSummary}
  | {ok: false; reason: "unavailable" | "not_found"};

export interface VariantEvidence {
  variantId: string;
  sourceOrdinal: number;
  chrom: string;
  position: number;
  ref: string;
  alt: string;
  sourceRef: string;
  sourceAlt: string;
  gene: string | null;
  consequence: string | null;
  impact: "HIGH" | "MODERATE" | "LOW" | "MODIFIER" | null;
  codingChange: string | null;
  proteinChange: string | null;
  variantType: string;
  embeddingDistance: number | null;
  withinSamplePercentile: number | null;
  scoreRank: number | null;
  annotated: boolean;
  scored: boolean;
  geneSelected: boolean;
  goLinked: boolean;
  dgidbMatched: boolean;
  legacySubset: boolean;
  unscoredReason: string | null;
}

export interface VariantPage {
  items: VariantEvidence[];
  page: number;
  pageSize: number;
  total: number;
  pages: number;
  subset: "complete" | "legacy";
}

export type VariantResult =
  | {ok: true; page: VariantPage}
  | {ok: false; reason: "unavailable"};

export interface EnrichmentTerm {
  displayRank: number;
  library: string;
  term: string;
  goId: string;
  gene: string;
  overlap: string;
  rawP: number | null;
  adjustedP: number;
  combinedScore: number | null;
  isSignificant: boolean;
}

export interface InteractionSummary {
  sourceState: SourceState;
  provisional: true;
  matchedGenes: string[];
  recordedInteractionCount: number;
  displayedResults: Array<{
    gene: string;
    embeddingDistance: number;
    drugNames: string[];
    aggregatedInteractionType: string;
  }>;
  rawRecordsAvailable: boolean;
  rawRecordsUnavailableReason: string | null;
}

const internalApiBase =
  process.env.GENEPROT_API_BASE_URL ?? "http://127.0.0.1:8000";

export async function getRun(runId: string): Promise<RunResult> {
  try {
    const response = await fetch(`${internalApiBase}/api/runs/${runId}`, {
      cache: "no-store",
      headers: {accept: "application/json"},
    });
    if (!response.ok) {
      return {ok: false, reason: response.status === 404 ? "not_found" : "unavailable"};
    }
    return {ok: true, run: (await response.json()) as RunSummary};
  } catch {
    return {ok: false, reason: "unavailable"};
  }
}

export async function getVariants(
  runId: string,
  query: URLSearchParams,
): Promise<VariantResult> {
  try {
    const response = await fetch(
      `${internalApiBase}/api/runs/${runId}/variants?${query.toString()}`,
      {cache: "no-store", headers: {accept: "application/json"}},
    );
    if (!response.ok) {
      return {ok: false, reason: "unavailable"};
    }
    return {ok: true, page: (await response.json()) as VariantPage};
  } catch {
    return {ok: false, reason: "unavailable"};
  }
}

async function getRunResource<T>(runId: string, resource: string): Promise<T | null> {
  try {
    const response = await fetch(`${internalApiBase}/api/runs/${runId}/${resource}`, {
      cache: "no-store",
      headers: {accept: "application/json"},
    });
    return response.ok ? await response.json() as T : null;
  } catch {
    return null;
  }
}

export function getEnrichment(runId: string): Promise<{sourceState: SourceState; provisional: true; items: EnrichmentTerm[]} | null> {
  return getRunResource(runId, "enrichment");
}

export function getInteractions(runId: string): Promise<InteractionSummary | null> {
  return getRunResource(runId, "interactions");
}
