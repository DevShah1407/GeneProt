import WorkspacePage from "../page";

export const metadata = {title: "Variant evidence"};

export default async function VariantsPage({
  params,
  searchParams,
}: {
  params: Promise<{runId: string}>;
  searchParams: Promise<Record<string, string | string[] | undefined>>;
}) {
  const query = await searchParams;
  return WorkspacePage({params, searchParams: Promise.resolve({...query, view: "variants"})});
}
