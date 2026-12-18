# GeneProt

GeneProt is a local research application for examining variant annotations, embedding-distance scores, functional enrichment, and recorded interaction evidence. Its outputs are provisional and do not establish diagnosis, treatment suitability, or clinical validity.

- `apps/web` contains the Next.js interface.
- `services/api` contains the FastAPI service and SQLite migrations.
- `services/worker` contains the Python analysis worker.
- `fixtures/inputs` and `apps/web/public/samples` contain public NIST GIAB benchmark excerpts.

Follow the [local setup instructions](docs/development.md) and choose **Research GRCh38** for new uploads.

- Upload UTF-8 VCF 4.2 or 4.3 as `.vcf`, `.vcf.gz`, or `.vcf.bgz`. The defaults allow up to 25 MiB both as uploaded and after decompression, with 1–10,000 variant records.
- Declare GRCh38 in the file header. The service checks REF against the installed indexed GRCh38 FASTA on primary chromosomes. Lifting coordinates to GRCh38 requires an external conversion.
- Upload PASS biallelic SNVs or simple, left-anchored indels with A/C/G/T alleles up to 50 bases. Multiallelic records, symbolic alleles, gVCF blocks, and complex replacements require preprocessing. Carbon scores SNVs with a complete 61-base reference window.
- Sites-only files analyse all supplied sites. With 1–8 sample columns, the file must supply GT and you must name the sample when multiple are present. The selected sample's ALT calls are retained. Homozygous reference and fully missing calls are omitted. Partial calls and files with no selected ALT receive explicit validation errors.

The input checksum covers the original uploaded bytes. The worker validates that input independently and persists a plain, selected VCF for the scientific stages. Model inference uses batches of 32 to bound activation memory. Model and reference availability, runtime, and downstream service limits still apply. The two notebook compatibility profiles retain their separate input and scientific behaviour.

The public checkout includes the archived-demo implementation. The archived case files and original research notebook are held separately. The app can start without them and reports that the archived evidence is unavailable. Live scientific stages require the configured local models and reference resources.

The [benchmark audit](docs/supported-vcf-runs-2026-09-27.md) describes the public inputs and what was verified. Germline benchmark runs test software execution and do not validate somatic cancer findings.
