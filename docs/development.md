# GeneProt development

Use Node.js 22–24, pnpm 11, Python 3.12, and uv 0.11 or newer.

```sh
cp .env.example .env
pnpm install --frozen-lockfile
uv sync --frozen --no-editable
pnpm dev
```

Open `http://127.0.0.1:3000`. The Next.js server proxies `/api` to the FastAPI service on port 8000. The Python worker reads queued jobs from SQLite and writes run artifacts under `runtime/`.

See `.env.example` for local paths to the indexed GRCh38 reference, SigProfiler references, SnpEff and Carbon resources. Provision these separately before running the corresponding analysis stages. Keep credentials, uploaded genomes and run artifacts local.
