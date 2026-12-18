"use client";

import {useEffect, useState} from "react";

type DemoIdentity = {
  identityStatus: "notebook_capture_match" | "unverified_preview";
  inputSha256: string;
  selectedSample: string | null;
  headerAssembly: string | null;
  recordCount: number;
  archivedRunId: string;
  identityBasis: string;
};

export function DemoInputLimitation({runId}: {runId: string}) {
  const [identity, setIdentity] = useState<DemoIdentity | null>(null);

  useEffect(() => {
    let active = true;
    fetch("/api/demo/session", {cache: "no-store"})
      .then((response) => response.ok ? response.json() as Promise<DemoIdentity> : null)
      .then((payload) => {
        if (active && payload?.archivedRunId === runId) setIdentity(payload);
      })
      .catch(() => { /* Direct archive browsing has no upload identity. */ });
    return () => { active = false; };
  }, [runId]);

  const matched = identity?.identityStatus === "notebook_capture_match";
  return (
    <li className="demo-input-limitation" aria-label="VCF demonstration provenance">
      <strong>VCF demonstration provenance</strong>
      <p>{identity
        ? "These are fixed archived results, not derived from this upload. No analysis of the uploaded VCF was performed."
        : "The archived results are fixed. Uploading a VCF through the demonstration checks input identity but does not run a new scientific analysis."}</p>
      {identity ? <>
        <p>{matched
          ? "The upload matches the complete VCF text captured in notebook cell 11. The original source file was not independently authenticated. Its header says GRCh37, while the archived table is labelled GRCh38; no correction or liftover has been applied. Archived calculations remain provisional."
          : "This upload does not match the archived notebook capture. It opens the preserved archive for preview only."}</p>
        <dl>
          <div><dt>Selected sample</dt><dd>{identity.selectedSample ?? "None in VCF"}</dd></div>
          <div><dt>Header build</dt><dd>{identity.headerAssembly ?? "Not declared"}</dd></div>
          <div><dt>Input records</dt><dd>{identity.recordCount}</dd></div>
          <div><dt>SHA-256</dt><dd title={identity.inputSha256}>{identity.inputSha256}</dd></div>
        </dl>
      </> : null}
    </li>
  );
}
