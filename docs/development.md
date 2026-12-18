# GeneProt development

Use Node.js 22–24, pnpm 11, Python 3.12, and uv 0.11 or newer.

```sh
cp .env.example .env
pnpm install --frozen-lockfile
uv sync --frozen --no-editable
pnpm dev
```

Open `http://127.0.0.1:3000`. The Next.js server proxies `/api` to the FastAPI service on port 8000. The Python worker reads queued jobs from SQLite and writes run artifacts under `runtime/`.

For an existing scientific installation, copy `.env.research.example` to
`.env.research` and fill in the local asset paths. Start all three services
from the main checkout with `node scripts/dev.mjs --research`. The launcher uses this file
for the web app, API, and worker. It can use an already provisioned Python
interpreter via `GENEPROT_PYTHON` and add an existing Java bin directory via
`GENEPROT_JAVA_BIN_DIR`. Keep the database, upload directory, and artifact
directory together when relocating a saved run. Leave both live evidence
services disabled for sensitive inputs unless the derived gene lists can be shared.

See `.env.example` for local paths to the indexed GRCh38 reference, SigProfiler references, SnpEff and Carbon resources. Provision these separately before running the corresponding analysis stages. Keep credentials, uploaded genomes and run artifacts local.

On macOS, keep scientific dependencies in a local folder outside iCloud Drive or
use Finder’s **Keep Downloaded** for the assets and the scientific Python
environments. Cloud placeholders can show a normal file size in Finder while
containing no local data. Point the `GENEPROT_*` settings at readable local copies,
then restart the API and worker. Use **Research GRCh38** for new uploads. This
profile verifies the pinned SigProfiler development commit and all 25 GRCh38
chromosome checksums before running.

Carbon also loads the Qwen3-4B-Base **tokenizer**. Set `HF_HUB_CACHE` to the
local Hugging Face Hub cache containing its tokenizer snapshot. Keep the
same resolved tokenizer revision when reproducing a run. A provisioning
command for the revision used in the local research runs is:

```sh
hf download Qwen/Qwen3-4B-Base config.json tokenizer.json tokenizer_config.json vocab.json merges.txt \
  --revision 906bfd4b4dc7f14ee4320094d8b41684abff8539 --cache-dir "$HF_HUB_CACHE"
mkdir -p "$HF_HUB_CACHE/models--Qwen--Qwen3-4B-Base/refs"
printf '%s' 906bfd4b4dc7f14ee4320094d8b41684abff8539 \
  > "$HF_HUB_CACHE/models--Qwen--Qwen3-4B-Base/refs/main"
```

Use a dedicated cache for this setup. Carbon inference uses the cached
tokenizer offline and records its resolved revision in the stage manifest.
