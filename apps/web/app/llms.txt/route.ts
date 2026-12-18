export function GET(): Response {
  const body = `# GeneProt\n\nGeneProt is a local-first research interface for inspectable variant evidence.\n\nArchived demonstration results are provisional and retain their original calculations.\nLive and archived source states are labelled separately.\nLive failures never fall back to archived results.\nThis is not a diagnostic or treatment system.\n`;
  return new Response(body, {headers: {"content-type": "text/plain; charset=utf-8"}});
}
