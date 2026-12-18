"use client";

import {useState} from "react";
import {useRouter} from "next/navigation";

type DemoUploadResponse = {
  archivedRunId?: string;
  detail?: {message?: string};
};

const hg002Example = "/samples/HG002_GRCh38_GIAB_v4.2.1_first32.vcf";

export function DemoUploadForm() {
  const router = useRouter();
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function submit(formData: FormData) {
    setBusy(true);
    setMessage("Checking VCF identity…");
    try {
      const response = await fetch("/api/demo/uploads", {method: "POST", body: formData});
      const payload = await response.json() as DemoUploadResponse;
      if (!response.ok || payload.archivedRunId !== "archived-tcga-cs-6668-01a") {
        setMessage(payload.detail?.message ?? "This file could not be read as a prepared VCF.");
        return;
      }
      router.push(`/workspace/${payload.archivedRunId}`);
    } catch {
      setMessage("The local demonstration API is unavailable. No result was substituted.");
    } finally {
      setBusy(false);
    }
  }

  async function useHg002Example() {
    setBusy(true);
    setMessage("Loading the public HG002 VCF…");
    try {
      const response = await fetch(hg002Example, {cache: "no-store"});
      if (!response.ok) {
        setMessage("The HG002 example VCF is unavailable. No result was substituted.");
        return;
      }
      const formData = new FormData();
      formData.append("file", new File([await response.blob()], hg002Example.split("/").at(-1)!, {type: "text/vcf"}));
      await submit(formData);
    } catch {
      setMessage("The HG002 example VCF could not be loaded. No result was substituted.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <details className="demo-upload-panel">
      <summary>Start VCF demonstration <span aria-hidden="true">↘</span></summary>
      <form action={submit}>
        <label htmlFor="demo-vcf">VCF for demonstration</label>
        <input id="demo-vcf" name="file" type="file" accept=".vcf,text/vcf,text/plain" required />
        <button className="primary-action" disabled={busy} type="submit">
          {busy ? "Checking input…" : "Open demonstration evidence"}<span aria-hidden="true">↗</span>
        </button>
        <div className="demo-example">
          <span>Real public VCF · NIST GIAB HG002 · GRCh38 · 32 variant excerpt</span>
          <div className="demo-example-actions">
            <button disabled={busy} onClick={useHg002Example} type="button">Use HG002 example</button>
            <a download href={hg002Example}>Download real HG002 VCF</a>
          </div>
          <small>
            HG002 is a germline benchmark, not a glioma sample. Its variant calls are real, but the archived glioma charts and report are not calculated from this VCF. <a href="https://www.nist.gov/programs-projects/faqs-genome-bottle" rel="noreferrer" target="_blank">NIST source and use terms ↗</a>
          </small>
        </div>
        <small>
          The exact notebook capture is identified by checksum, sample and build. Any other valid VCF opens the same archived evidence as an explicitly unverified preview, not a new analysis.
        </small>
        <small>
          Locally prepared notebook capture: <code>runtime/demo-input/TCGA-CS-6668-01A.notebook-capture.vcf</code>. It is not distributed by this site.
        </small>
        {message ? <p role="status">{message}</p> : null}
      </form>
    </details>
  );
}
