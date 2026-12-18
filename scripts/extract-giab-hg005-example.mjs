// Derive one real HG005 call from an independently sourced NIST GIAB GRCh38 VCF.
// Input is the first 128 KiB compressed prefix, never the 139 MB full archive.
import {spawnSync} from "node:child_process";
import {createHash} from "node:crypto";
import {mkdirSync, readFileSync, writeFileSync} from "node:fs";
import {dirname, resolve} from "node:path";

const sourceUrl = "https://ftp-trace.ncbi.nlm.nih.gov/giab/ftp/release/ChineseTrio/HG005_NA24631_son/NISTv4.2.1/GRCh38/HG005_GRCh38_1_22_v4.2.1_benchmark.vcf.gz";
const expectedPrefixSha256 = "f8dc616ddbbaff2e1ed4a6fb734eb0538ac22f95c4233dbf2782a7fad010f33e";
const outputPath = resolve("fixtures/inputs/HG005_GRCh38_GIAB_v4.2.1_first1.vcf");
const prefix = readFileSync(process.argv[2] ?? "/tmp/geneprot-hg005-prefix.gz");
const prefixHash = createHash("sha256").update(prefix).digest("hex");
if (prefix.length !== 131072 || prefixHash !== expectedPrefixSha256) {
  throw new Error(`HG005 source prefix mismatch: ${prefix.length} bytes; ${prefixHash}`);
}
const unpacked = spawnSync("gzip", ["-dc"], {input: prefix, maxBuffer: 32 * 1024 * 1024});
const lines = unpacked.stdout.toString("utf8").split(/\r?\n/);
const column = lines.findIndex((line) => line.startsWith("#CHROM\t"));
if (column < 0 || !lines[0].startsWith("##fileformat=VCFv4.2")) {
  throw new Error("HG005 source VCF header not found");
}
const first = lines[column + 1];
if (!first?.startsWith("chr1\t613111\t.\tC\tT\t") || first.split("\t").length !== 10) {
  throw new Error("HG005 first complete record changed");
}
const derived = [
  ...lines.slice(0, column),
  "##reference=GRCh38",
  `##geneprot_source_url=${sourceUrl}`,
  "##geneprot_derivation=first_complete_variant_record_from_GIAB_v4.2.1",
  lines[column],
  first,
  "",
].join("\n");
mkdirSync(dirname(outputPath), {recursive: true});
writeFileSync(outputPath, derived, "utf8");
console.log(`${outputPath}\n${createHash("sha256").update(derived).digest("hex")}`);
