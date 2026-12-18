import {createReadStream} from "node:fs";
import {readdir, stat} from "node:fs/promises";
import {join, relative} from "node:path";
import process from "node:process";
import {createGzip} from "node:zlib";

const clientRoot = join(process.cwd(), "apps/web/.next/static");

async function filesUnder(directory) {
  const entries = await readdir(directory, {withFileTypes: true});
  const nested = await Promise.all(entries.map((entry) => {
    const path = join(directory, entry.name);
    return entry.isDirectory() ? filesUnder(path) : [path];
  }));
  return nested.flat();
}

async function gzipSize(file) {
  return new Promise((resolve, reject) => {
    let bytes = 0;
    createReadStream(file)
      .pipe(createGzip({level: 9}))
      .on("data", (chunk) => { bytes += chunk.length; })
      .on("end", () => resolve(bytes))
      .on("error", reject);
  });
}

const javascript = (await filesUnder(clientRoot)).filter((file) => file.endsWith(".js"));
const rows = await Promise.all(javascript.map(async (file) => ({
  file: relative(process.cwd(), file),
  rawBytes: (await stat(file)).size,
  gzipBytes: await gzipSize(file),
})));
rows.sort((left, right) => right.rawBytes - left.rawBytes);

const report = {
  generatedFrom: "apps/web/.next/static",
  chunkCount: rows.length,
  totalRawBytes: rows.reduce((total, row) => total + row.rawBytes, 0),
  totalGzipBytes: rows.reduce((total, row) => total + row.gzipBytes, 0),
  largestChunks: rows.slice(0, 12),
};

console.log(JSON.stringify(report, null, 2));
