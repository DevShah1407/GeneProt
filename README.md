# GeneProt

GeneProt is a local research application for examining variant annotations, embedding-distance scores, functional enrichment, and recorded interaction evidence. Its outputs are provisional and do not establish diagnosis, treatment suitability, or clinical validity.

- `apps/web` contains the Next.js interface.
- `services/api` contains the FastAPI service and SQLite migrations.
- `services/worker` contains the Python analysis worker.
- `fixtures/inputs` and `apps/web/public/samples` contain public NIST GIAB benchmark excerpts.

Follow the [local setup instructions](docs/development.md). For new inputs, use the `research-grch38-v1` profile and a plain GRCh38 VCF 4.2 or 4.3 up to 1 MiB, with 1–64 PASS biallelic SNVs or supported simple indels and at most eight named samples. The pipeline checks REF alleles against the configured indexed FASTA and requires a sample selection for multisample files.

The public checkout includes the archived-demo implementation. The archived case files and original research notebook are held separately. The app can start without them and reports that the archived evidence is unavailable. Live scientific stages require the configured local models and reference resources.

The [benchmark audit](docs/supported-vcf-runs-2026-09-27.md) describes the public inputs and what was verified. Germline benchmark runs test software execution and do not validate somatic cancer findings.
