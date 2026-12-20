import Link from "next/link";

import {BrandLockup} from "@/components/brand-mark";
import {EvidenceLineage} from "@/components/evidence-lineage";
import {DemoUploadForm} from "@/components/workspace/demo-upload-form";
import {UploadForm} from "@/components/workspace/upload-form";
import {getRun, type RunCounts} from "@/lib/api";

const archivedRunId = "archived-tcga-cs-6668-01a";
// Public reference cases documented in the scientific audits. Never substitute
// these records for a submitted VCF; only expose records that exist locally.
const reviewedRuns: {id: string; label: string; sample: string; profile: string; report?: boolean}[] = [
  {id: "e2a878f2b7dc48caa3f066273fd47bc2", label: "HG005 · completed enrichment and interactions report", sample: "HG005", profile: "research-grch38-v1", report: true},
  {id: "110bff5549954dfd9a6ef9065709e68b", label: "HG005 · 64-SNV excerpt", sample: "HG005", profile: "research-grch38-v1"},
  {id: "09fdb68fb08948838979d506a116402d", label: "HG002 · 32-record excerpt", sample: "HG002", profile: "research-grch38-v1"},
  {id: "c409c3cf27b54b79a450b8a63c5562ea", label: "HG005 · single-record excerpt", sample: "HG005", profile: "research-grch38-v1"},
  {id: "3fd586bad619458cb14f0e4377abff48", label: "Prepared glioma · notebook projection", sample: "TCGA-CS-6668-01A", profile: "sigprofiler-grch38-edccbea6b"},
];
const unavailableCounts: RunCounts = {
  inputRecords: 0,
  annotatedRecords: 0,
  scoredSnvs: 0,
  unscoredInsertions: 0,
  selectedGenes: 0,
  goLinkedRows: 0,
  dgidbMatchedGenes: 0,
  dgidbInteractionRecords: 0,
};

export default async function HomePage() {
  const [result, ...saved] = await Promise.all([getRun(archivedRunId), ...reviewedRuns.map((run) => getRun(run.id))]);
  const counts = result.ok ? result.run.counts : unavailableCounts;
  const savedExamples = saved.flatMap((item, index) => {
    const {id, sample, profile, label, report} = reviewedRuns[index];
    if (!item.ok || item.run.id !== id || item.run.sampleId !== sample || item.run.scientificProfile !== profile || (report && item.run.status !== "completed")) return [];
    return [{run: item.run, label, href: `/workspace/${id}${report ? "/report" : ""}`}];
  });

  return (
    <main id="main-content">
      <header className="masthead">
        <Link className="brand-link" href="/" aria-label="GeneProt home">
          <BrandLockup />
        </Link>
        <nav aria-label="Primary navigation">
          <Link href="/research">Research &amp; Methods</Link>
          <span className="nav-index">REGISTER / 001</span>
        </nav>
      </header>

      <section className="hero-grid" aria-labelledby="page-title">
        <div className="registration-column">
          <div className="registration-cross" aria-hidden="true" />
          <span>GP–EV / ARCHIVE</span>
          <span>REV. 02</span>
        </div>

        <div className="hero-copy">
          <p className="eyebrow">Variant-to-function research interface</p>
          <h1 id="page-title">GeneProt</h1>
          <p className="hero-thesis">
            Inspect the evidence chain.<br />Keep every denominator visible.
          </p>
          <p className="hero-description">
            Analyze supported GRCh38 VCFs and inspect the evidence from variants
            to function. Review the preserved glioma workflow separately from new research runs.
          </p>

          <div className="status-note">
            <span className="status-signal" aria-hidden="true" />
            <div>
              <strong>Provisional research output</strong>
              <span>Not a diagnostic or treatment system.</span>
            </div>
          </div>

          <UploadForm placement="hero" />
          <DemoUploadForm />

          {result.ok ? (
            <Link className="primary-action" href={`/workspace/${result.run.id}`}>
              Open archived evidence
              <span aria-hidden="true">↗</span>
            </Link>
          ) : (
            <div className="unavailable-state" role="status">
              <strong>Archived evidence unavailable</strong>
              <span>The API did not return the archived record. No substitute data are shown.</span>
            </div>
          )}
          <Link className="text-action" href="/research">
            Review the research boundary <span aria-hidden="true">→</span>
          </Link>
        </div>

        <div className={`evidence-plate ${result.ok ? "" : "is-unavailable"}`}>
          <div className="plate-header">
            <div>
              <span className="eyebrow">Archived evidence lineage</span>
              <h2>What remained at each stage</h2>
            </div>
            <div className="plate-state">
              <span>ARCHIVED</span>
              <strong>{result.ok ? "ARCHIVE REVIEWED" : "UNAVAILABLE"}</strong>
            </div>
          </div>
          {result.ok ? (
            <EvidenceLineage counts={counts} />
          ) : (
            <div className="plate-unavailable">
              <span>NO RECORD LOADED</span>
              <p>Lineage values require a successful response from the archived-run API.</p>
            </div>
          )}
          <div className="plate-footer">
            <span>Profile / notebook-v2-archived</span>
            <span>Counts / source preserved</span>
          </div>
          {savedExamples.length > 0 ? <section className="saved-runs" aria-label="Saved computed examples">
            <h2>Saved computed examples</h2>
            <p>Open existing local evidence without starting another analysis. GIAB germline excerpts test execution, not somatic cancer findings.</p>
            {savedExamples.map(({run, label, href}) => <Link key={run.id} href={href}>
              <strong>{label}</strong><span aria-hidden="true">↗</span>
              <small>{run.status.replaceAll("_", " ")} · {run.counts.inputRecords} input {run.counts.inputRecords === 1 ? "record" : "records"} · {run.scientificProfile === "research-grch38-v1" ? "Corrected research profile" : "Historical coordinates / development SigProfiler"}</small>
            </Link>)}
          </section> : null}
        </div>
      </section>

      <section className="principles" aria-labelledby="principles-title">
        <div className="section-marker">
          <span>02</span>
          <span>READING PROTOCOL</span>
        </div>
        <div className="principles-heading">
          <p className="eyebrow">Research controls</p>
          <h2 id="principles-title">The interface does not smooth over uncertainty.</h2>
        </div>
        <div className="principle-list">
          <article>
            <span>01 / ORIGIN</span>
            <h3>Archived and live never blur.</h3>
            <p>Every result, artifact, and status carries its source state. A failed live run remains a failed live run.</p>
          </article>
          <article>
            <span>02 / ATTRITION</span>
            <h3>Missing records remain legible.</h3>
            <p>Insertions, threshold exclusions, and service limitations stay attached to the stage where they occurred.</p>
          </article>
          <article>
            <span>03 / PROVENANCE</span>
            <h3>Outputs point back to process.</h3>
            <p>Artifacts retain stage, checksum, profile, and dependency context for inspection—not retrospective certainty.</p>
          </article>
        </div>
      </section>

      <footer className="site-footer">
        <BrandLockup />
        <p>Original archived calculations are preserved unchanged and labelled provisional.</p>
        <span>LOCAL RESEARCH SYSTEM</span>
      </footer>
    </main>
  );
}
