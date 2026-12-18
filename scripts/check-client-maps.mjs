import {readFile, readdir, stat} from "node:fs/promises";
import {join, relative} from "node:path";
import process from "node:process";

const clientRoot = join(process.cwd(), "apps/web/.next/static");
const forbidden = [
  "Glioma_Analysis_v2.ipynb",
  "fixtures/archived",
  "services/api",
  "geneprot_worker",
  "GENEPROT_CARBON_MODEL_PATH",
  "GENEPROT_REFERENCE_FASTA",
];

async function filesUnder(directory) {
  const entries = await readdir(directory, {withFileTypes: true});
  const nested = await Promise.all(entries.map((entry) => {
    const path = join(directory, entry.name);
    return entry.isDirectory() ? filesUnder(path) : [path];
  }));
  return nested.flat();
}

const files = (await filesUnder(clientRoot)).filter((file) => /\.(?:js|map)$/.test(file));
const findings = [];
const sourceMaps = [];
let bytes = 0;

for (const file of files) {
  if (file.endsWith(".map")) sourceMaps.push(relative(process.cwd(), file));
  const [content, metadata] = await Promise.all([readFile(file, "utf8"), stat(file)]);
  bytes += metadata.size;
  for (const token of forbidden) {
    if (content.includes(token)) findings.push({file: relative(process.cwd(), file), token});
  }
}

if (findings.length > 0 || sourceMaps.length > 0) {
  console.error(JSON.stringify({status: "failed", findings, sourceMaps}, null, 2));
  process.exit(1);
}

console.log(JSON.stringify({status: "passed", filesScanned: files.length, bytesScanned: bytes}, null, 2));
