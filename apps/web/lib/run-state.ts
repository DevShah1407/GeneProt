export const impacts = ["HIGH", "MODERATE", "LOW", "MODIFIER"] as const;
export const stages = ["annotated", "scored", "selected", "go_linked", "dgidb_matched"] as const;
export const subsets = ["complete", "legacy"] as const;
export const sorts = ["score_desc", "score_asc", "source", "gene", "position"] as const;

export type RunQuery = {
  view: string;
  variant?: string;
  q?: string;
  impact?: (typeof impacts)[number];
  stage?: (typeof stages)[number];
  subset: (typeof subsets)[number];
  sort: (typeof sorts)[number];
  page: number;
};

type RawQuery = Record<string, string | string[] | undefined>;

function scalar(value: string | string[] | undefined): string | undefined {
  return Array.isArray(value) ? value[0] : value;
}

function member<T extends readonly string[]>(values: T, value: string | undefined): T[number] | undefined {
  return value && values.includes(value) ? (value as T[number]) : undefined;
}

export function parseRunQuery(raw: RawQuery): RunQuery {
  const parsedPage = Number.parseInt(scalar(raw.page) ?? "1", 10);
  return {
    view: scalar(raw.view) ?? "overview",
    variant: scalar(raw.variant),
    q: scalar(raw.q),
    impact: member(impacts, scalar(raw.impact)),
    stage: member(stages, scalar(raw.stage)),
    subset: member(subsets, scalar(raw.subset)) ?? "complete",
    sort: member(sorts, scalar(raw.sort)) ?? "score_desc",
    page: Number.isFinite(parsedPage) && parsedPage > 0 ? parsedPage : 1,
  };
}

export function toVariantSearch(query: RunQuery): URLSearchParams {
  const params = new URLSearchParams({
    page: String(query.page),
    page_size: "50",
    subset: query.subset,
    sort: query.sort,
  });
  if (query.q) params.set("q", query.q);
  if (query.impact) params.set("impact", query.impact);
  if (query.stage) params.set("stage", query.stage);
  return params;
}

export function withRunQuery(runId: string, query: RunQuery): string {
  const path = query.view === "variants"
    ? `/workspace/${runId}/variants`
    : `/workspace/${runId}`;
  const params = new URLSearchParams();
  if (query.variant) params.set("variant", query.variant);
  if (query.q) params.set("q", query.q);
  if (query.impact) params.set("impact", query.impact);
  if (query.stage) params.set("stage", query.stage);
  if (query.subset !== "complete") params.set("subset", query.subset);
  if (query.sort !== "score_desc") params.set("sort", query.sort);
  if (query.page !== 1) params.set("page", String(query.page));
  const serialized = params.toString();
  return serialized ? `${path}?${serialized}` : path;
}
