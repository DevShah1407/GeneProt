import {defineConfig, devices} from "@playwright/test";

const webPort = Number(process.env.GENEPROT_E2E_WEB_PORT ?? 3400);
const apiPort = Number(process.env.GENEPROT_E2E_API_PORT ?? 8400);
const baseURL = `http://127.0.0.1:${webPort}`;
const runtime = "runtime/e2e-unprovisioned";

export default defineConfig({
  testDir: "./tests/e2e",
  fullyParallel: false,
  retries: 0,
  timeout: 30_000,
  expect: {timeout: 8_000},
  reporter: [["list"]],
  use: {
    baseURL,
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
  },
  projects: [
    {name: "chromium", use: {...devices["Desktop Chrome"]}},
  ],
  webServer: {
    command: "node scripts/dev.mjs",
    env: {
      GENEPROT_WEB_PORT: String(webPort),
      GENEPROT_NEXT_DIST_DIR: ".next-e2e",
      GENEPROT_API_PORT: String(apiPort),
      GENEPROT_API_BASE_URL: `http://127.0.0.1:${apiPort}`,
      GENEPROT_PUBLIC_ORIGIN: baseURL,
      GENEPROT_RUNTIME_ROOT: runtime,
      GENEPROT_DATABASE_PATH: `${runtime}/geneprot.sqlite3`,
      GENEPROT_ARTIFACT_ROOT: `${runtime}/artifacts`,
      GENEPROT_UPLOAD_ROOT: `${runtime}/uploads`,
      GENEPROT_REFERENCE_FASTA: "",
      GENEPROT_SIGPROFILER_REFERENCE_ROOT: "",
      GENEPROT_SIGPROFILER_REFERENCE_VERSION: "",
      GENEPROT_SNPEFF_JAR: "",
      GENEPROT_SNPEFF_DATA_DIR: "",
      GENEPROT_SNPEFF_VERSION: "",
      GENEPROT_CARBON_MODEL_PATH: "",
      GENEPROT_CARBON_MODEL_REVISION: "",
      GENEPROT_ENABLE_LIVE_ENRICHR: "0",
      GENEPROT_ENABLE_LIVE_DGIDB: "0",
      GENEPROT_VALIDATE_DELAY_SECONDS: "2",
      UV_NO_SYNC: "1",
    },
    url: baseURL,
    reuseExistingServer: !process.env.CI,
    timeout: 60_000,
  },
});
