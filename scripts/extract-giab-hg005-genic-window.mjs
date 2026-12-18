// Reproducible, bounded HG005 window from the same independently archived GIAB source.
// Use this only as a technical research test, never as glioma evidence.
import {spawnSync} from "node:child_process";
import {createHash} from "node:crypto";
import {readFileSync, writeFileSync} from "node:fs";
import {resolve} from "node:path";

const sourceUrl = "https://ftp-trace.ncbi.nlm.nih.gov/giab/ftp/release/ChineseTrio/HG005_NA24631_son/NISTv4.2.1/GRCh38/HG005_GRCh38_1_22_v4.2.1_benchmark.vcf.gz";
const prefix = readFileSync(process.argv[2] ?? "/tmp/geneprot-hg005-prefix.gz");
const prefixHash = createHash("sha256").update(prefix).digest("hex");
if (prefix.length !== 131072 || prefixHash !== "f8dc616ddbbaff2e1ed4a6fb734eb0538ac22f95c4233dbf2782a7fad010f33e") {
  throw new Error(`Unexpected HG005 compressed source prefix: ${prefixHash}`);
}
const unpacked = spawnSync("gzip", ["-dc"], {input: prefix, maxBuffer: 32 * 1024 * 1024});
const lines = unpacked.stdout.toString("utf8").split(/\r?\n/);
const header = lines.findIndex((line) => line.startsWith("#CHROM\t"));
if (header < 0 || !lines[0].startsWith("##fileformat=VCFv4.2")) throw new Error("Invalid GIAB header");
const selected = lines.slice(header + 1).filter((line) => {
  const fields = line.split("\t");
  return fields.length === 10 && fields[0] === "chr1" && Number(fields[1]) >= 1000000 &&
    /^[ACGT]$/.test(fields[3]) && /^[ACGT]$/.test(fields[4]) && fields[6] === "PASS";
}).slice(0, 64);
if (selected.length !== 64 || !selected[0].startsWith("chr1\t1000079\t")) {
  throw new Error("Expected 64 complete HG005 SNVs beginning at chr1:1000079");
}
const body = [
  ...lines.slice(0, header),
  "##reference=GRCh38",
  `##geneprot_source_url=${sourceUrl}`,
  "##geneprot_derivation=first_64_complete_PASS_SNVS_at_or_after_chr1_1000000",
  lines[header],
  ...selected,
  "",
].join("\n");
const target = resolve("fixtures/inputs/HG005_GRCh38_GIAB_v4.2.1_64snv_window.vcf");
writeFileSync(target, body, "utf8");
console.log(`${target}\n${createHash("sha256").update(body).digest("hex")}`);
