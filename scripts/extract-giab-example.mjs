// Reproducibly derive a small public VCF from the NIST GIAB HG002 benchmark.
// This is an excerpt of real calls, not a glioma sample or GeneProt result.
import {spawnSync} from "node:child_process";
import {createHash} from "node:crypto";
import {mkdirSync, readFileSync, writeFileSync} from "node:fs";
import {dirname, resolve} from "node:path";

const sourceUrl = "https://ftp-trace.ncbi.nlm.nih.gov/giab/ftp/release/AshkenazimTrio/HG002_NA24385_son/NISTv4.2.1/GRCh38/HG002_GRCh38_1_22_v4.2.1_benchmark.vcf.gz";
const expectedPrefixSha256 = "d5cff3c338eada7be5f02773c18d572cd64478208916c301ec3c66eb67550477";
const expectedOutputSha256 = "a43f465b9ff52ef9381bb151f10970f8d743545982e5f4417402c64585dd7f37";
const outputPath = resolve("apps/web/public/samples/HG002_GRCh38_GIAB_v4.2.1_first32.vcf");
const range = "bytes=0-131071";

let compressed;
if (process.argv[2]) {
  compressed = readFileSync(process.argv[2]);
} else {
  const response = await fetch(sourceUrl, {headers: {Range: range}});
  if (response.status !== 206 || !response.headers.get("content-range")?.startsWith("bytes 0-131071/")) {
    throw new Error(`Expected a 128 KiB partial response; received HTTP ${response.status}`);
  }
  compressed = Buffer.from(await response.arrayBuffer());
}

const prefixSha256 = createHash("sha256").update(compressed).digest("hex");
if (compressed.length !== 131072 || prefixSha256 !== expectedPrefixSha256) {
  throw new Error(`GIAB source prefix changed: ${compressed.length} bytes, SHA-256 ${prefixSha256}`);
}

// The deliberate range cutoff makes gzip report an incomplete stream after
// emitting complete header/record lines. Only the first 32 complete rows are used.
const unpacked = spawnSync("gzip", ["-dc"], {input: compressed, maxBuffer: 32 * 1024 * 1024});
const lines = unpacked.stdout.toString("utf8").split(/\r?\n/);
const columnIndex = lines.findIndex((line) => line.startsWith("#CHROM\t"));
if (columnIndex < 0 || !lines[0].startsWith("##fileformat=VCFv4.2")) {
  throw new Error("GIAB source header was not present in the downloaded prefix");
}
const records = lines.slice(columnIndex + 1, columnIndex + 33);
if (records.length !== 32 || records.some((line) => line.split("\t").length !== 10)) {
  throw new Error("GIAB source prefix did not contain 32 complete single-sample records");
}
const derived = [
  ...lines.slice(0, columnIndex),
  "##reference=GRCh38",
  `##geneprot_source_url=${sourceUrl}`,
  "##geneprot_derivation=first_32_complete_variant_records_from_GIAB_v4.2.1",
  lines[columnIndex],
  ...records,
  "",
].join("\n");
const outputSha256 = createHash("sha256").update(derived).digest("hex");
if (outputSha256 !== expectedOutputSha256) {
  throw new Error(`GIAB-derived excerpt changed: SHA-256 ${outputSha256}`);
}
mkdirSync(dirname(outputPath), {recursive: true});
writeFileSync(outputPath, derived, "utf8");
console.log(`${outputPath}\n${outputSha256}`);
