"use client";

import {useState} from "react";
import {useRouter} from "next/navigation";

const hg002Example = "/samples/HG002_GRCh38_GIAB_v4.2.1_first32.vcf";

export function UploadForm({placement = "workspace"}: {placement?: "workspace" | "hero"}) {
  const router = useRouter();
  const [message, setMessage] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const [scientificProfile, setScientificProfile] = useState("research-grch38-v1");

  async function submit(formData: FormData) {
    const sample = String(formData.get("sample_id") ?? "").trim();
    if (sample) formData.set("sample_id", sample);
    else formData.delete("sample_id");
    setFailed(false);
    setBusy(true);
    setMessage("Validating selected VCF…");
    try {
      const response = await fetch("/api/runs", {
        method: "POST",
        headers: {"Idempotency-Key": crypto.randomUUID()},
        body: formData,
      });
      const payload = await response.json() as {id?: string; detail?: {message?: string; lineNumber?: number; sampleIds?: string[]}};
      if (!response.ok || !payload.id) {
        setFailed(true);
        setMessage([payload.detail?.message ?? "The VCF was not accepted.", payload.detail?.lineNumber ? `Line ${payload.detail.lineNumber}.` : "", payload.detail?.sampleIds?.length ? `Available samples: ${payload.detail.sampleIds.join(", ")}.` : ""].filter(Boolean).join(" "));
        return;
      }
      router.push(`/workspace/${payload.id}`);
    } catch {
      setFailed(true);
      setMessage("The live API is unavailable. No archived result was substituted.");
    } finally {
      setBusy(false);
    }
  }

  async function useHg002Example() {
    setFailed(false);
    setBusy(true);
    setMessage("Loading the real HG002 VCF for live validation…");
    try {
      const response = await fetch(hg002Example, {cache: "no-store"});
      if (!response.ok) {
        setFailed(true);
        setMessage("The HG002 benchmark VCF is unavailable. No run was created.");
        return;
      }
      const formData = new FormData();
      formData.append("file", new File([await response.blob()], hg002Example.split("/").at(-1)!, {type: "text/vcf"}));
      formData.append("declared_assembly", "GRCh38");
      formData.append("scientific_profile", scientificProfile);
      formData.append("sample_id", "HG002");
      if (scientificProfile === "research-grch38-v1") formData.append("variant_origin", "germline_technical");
      await submit(formData);
    } catch {
      setFailed(true);
      setMessage("The HG002 benchmark VCF could not be loaded. No run was created.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <details className={`upload-panel${placement === "hero" ? " upload-panel--hero" : ""}`}>
      <summary>Start live analysis</summary>
      <form onSubmit={(event) => { event.preventDefault(); void submit(new FormData(event.currentTarget)); }} aria-busy={busy}>
        <label>
          <span>GRCh38 VCF</span>
          <input name="file" type="file" accept={scientificProfile === "research-grch38-v1" ? ".vcf,.vcf.gz,.vcf.bgz" : ".vcf"} required />
        </label>
        <label>
          <span>Declared assembly</span>
          <select name="declared_assembly" defaultValue="GRCh38">
            <option value="GRCh38">GRCh38</option>
            <option value="GRCh37">GRCh37</option>
          </select>
        </label>
        <label>
          <span>Scientific profile</span>
          <select name="scientific_profile" value={scientificProfile} onChange={(event) => setScientificProfile(event.target.value)}>
            <option value="research-grch38-v1">Research GRCh38 · corrected coordinates</option>
            <option value="notebook-v2-compat">Notebook v2 compatibility</option>
            <option value="sigprofiler-grch38-edccbea6b">Verified GRCh38 SigProfiler · development commit</option>
          </select>
        </label>
        {scientificProfile === "research-grch38-v1" ? <>
          <label><span>Selected sample</span><input name="sample_id" type="text" placeholder="Required only for multisample VCFs" /></label>
          <label><span>Variant origin</span><select name="variant_origin" defaultValue="germline_technical">
            <option value="germline_technical">Germline / technical benchmark</option>
            <option value="somatic_unverified">Somatic (user-declared, unverified)</option>
          </select></label>
          <small>VCF 4.2 or 4.3, plain or gzip-compressed. Up to 25 MiB after decompression and 10,000 records. Use GRCh38, PASS biallelic SNVs or simple indels, and up to eight sample columns. Sites-only files are accepted.</small>
          <small>Germline mutation-context spectra are technical benchmarks. Somatic origin is user-declared.</small>
        </> : null}
        {scientificProfile === "sigprofiler-grch38-edccbea6b" ? <small>This opt-in profile uses a pinned SigProfiler development commit. It retains the notebook Carbon coordinate defect and GRCh37/GRCh38 conflict; results remain provisional.</small> : null}
        <button className="secondary-button" disabled={busy} type="submit">{busy ? "Submitting…" : "Validate & queue"}</button>
        <button className="live-example-button" disabled={busy} onClick={useHg002Example} type="button">Analyze HG002 benchmark VCF</button>
        <small>HG002 is a real germline benchmark, not a glioma sample. This starts a separate live run, never the archived demonstration. Scientific stages require local model and reference assets.</small>
        <small>VCF only. Missing dependencies stop the live run; demonstration data are never used as fallback.</small>
        {message ? <p className={failed ? "upload-error" : ""} role={failed ? "alert" : "status"}>{message}</p> : null}
      </form>
    </details>
  );
}
