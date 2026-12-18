import Link from "next/link";
import type {ReactNode} from "react";

import {BrandLockup} from "@/components/brand-mark";
import {DemoInputLimitation} from "@/components/workspace/demo-input-limitation";
import type {RunSummary} from "@/lib/api";

export function AnalysisShell({run, section, title, description, children}: {
  run: RunSummary; section: string; title: string; description: string; children: ReactNode;
}) {
  const archived = run.sourceState === "archived_demo";
  return (
    <main id="main-content" className="analysis-shell">
      <header className="analysis-masthead">
        <Link className="brand-link" href="/"><BrandLockup /></Link>
        <div className={`source-banner source-${run.sourceState}`}><span aria-hidden="true" /><div><strong>{archived ? "Archived demonstration data" : "Live analysis run"}</strong><small>Provisional research output</small></div></div>
        <Link href={`/workspace/${run.id}`}>Return to register ↙</Link>
      </header>
      <div className="analysis-heading">
        <span className="analysis-index">{section}</span>
        <div><p className="eyebrow">Connected evidence view</p><h1>{title}</h1><p>{description}</p></div>
        <nav aria-label="Evidence views">
          <Link aria-current={title === "Variant landscape" ? "page" : undefined} href={`/workspace/${run.id}/mutation-context`}>Variant landscape</Link>
          <Link aria-current={title === "Functional enrichment" ? "page" : undefined} href={`/workspace/${run.id}/enrichment`}>Enrichment</Link>
          <Link aria-current={title === "Interaction evidence" ? "page" : undefined} href={`/workspace/${run.id}/interactions`}>Interactions</Link>
          <Link href={`/workspace/${run.id}/report`}>Report</Link>
        </nav>
      </div>
      <div className="analysis-identity"><strong>{run.sampleId ?? "Sample not recorded"}</strong><span>{run.detectedAssembly ?? run.declaredAssembly ?? "Build unresolved"}</span><span>{run.scientificProfile}</span><span>Run: {run.status.replaceAll("_", " ")}</span></div>
      {run.knownIssues.length || archived ? <details className="analysis-limitations">
        <summary>Limitations and provenance</summary>
        <ul>
          {archived ? <DemoInputLimitation runId={run.id} /> : null}
          {run.knownIssues.map((issue) => <li key={issue}>{issue}</li>)}
        </ul>
      </details> : null}
      {!archived && (run.scientificProfile === "notebook-v2-compat" || run.scientificProfile === "sigprofiler-grch38-edccbea6b") ? (
        <aside className="compatibility-warning" role="note">
          <strong>{run.scientificProfile === "notebook-v2-compat" ? "Notebook compatibility profile" : "Versioned development-commit profile"}</strong>
          <p>Live results preserve the original Carbon coordinate defect and reference-build conflict. No correction or liftover has been applied.{run.scientificProfile === "sigprofiler-grch38-edccbea6b" ? " SigProfiler uses a pinned development commit; the notebook retained no raw matrices for exact historical comparison." : ""}</p>
        </aside>
      ) : null}
      {!archived && run.scientificProfile === "research-grch38-v1" ? <aside className="compatibility-warning" role="note">
        <strong>Corrected research profile · provisional</strong>
        <p>GRCh38 REF alleles were validated and Carbon coordinates corrected. These scores are not notebook-compatible. Germline mutation spectra are technical outputs, not somatic signatures; no clinical validity is claimed.</p>
      </aside> : null}
      <div className="analysis-content">{children}</div>
    </main>
  );
}
