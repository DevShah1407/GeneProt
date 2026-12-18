import {spawn} from "node:child_process";
import {delimiter, join, resolve} from "node:path";
import process from "node:process";

const repositoryRoot = process.cwd();
const namedConfig = process.env.GENEPROT_ENV_FILE
  ?? (process.argv.includes("--research") ? ".env.research" : undefined);
try {
  process.loadEnvFile(resolve(repositoryRoot, namedConfig ?? ".env"));
} catch (error) {
  if (error.code !== "ENOENT" || namedConfig) throw error;
}

const pythonSourcePath = [
  join(repositoryRoot, "services/api"),
  join(repositoryRoot, "services/worker"),
  process.env.PYTHONPATH,
].filter(Boolean).join(delimiter);

const serviceEnvironment = {...process.env, PYTHONPATH: pythonSourcePath};
if (namedConfig) serviceEnvironment.GENEPROT_ENV_FILE = resolve(repositoryRoot, namedConfig);
if (process.env.GENEPROT_JAVA_BIN_DIR) {
  serviceEnvironment.PATH = [
    resolve(repositoryRoot, process.env.GENEPROT_JAVA_BIN_DIR),
    process.env.PATH,
  ].filter(Boolean).join(delimiter);
}
const localPython = process.env.GENEPROT_PYTHON;
const pythonService = (module, entryPoint) => localPython
  ? {command: resolve(repositoryRoot, localPython), args: ["-c", `from ${module} import main; main()`]}
  : {command: "uv", args: ["run", entryPoint]};

const services = [
  {
    name: "web",
    command: process.execPath,
    args: [
      join(repositoryRoot, "apps/web/node_modules/next/dist/bin/next"),
      "dev", ...(process.env.GENEPROT_WEBPACK === "1" ? ["--webpack"] : []),
      "-H", "127.0.0.1", "-p", process.env.GENEPROT_WEB_PORT ?? "3000",
    ],
    cwd: join(repositoryRoot, "apps/web"),
  },
  {name: "api", ...pythonService("geneprot.app", "geneprot-api"), cwd: repositoryRoot},
  {name: "worker", ...pythonService("geneprot_worker.worker", "geneprot-worker"), cwd: repositoryRoot},
];

const children = services.map((service) => {
  const child = spawn(service.command, service.args, {
    cwd: service.cwd,
    detached: false,
    env: serviceEnvironment,
    stdio: "inherit",
  });
  child.on("error", (error) => {
    console.error(`[${service.name}] failed to start: ${error.message}`);
    void stop(1);
  });
  return {...service, child};
});

let stopping = false;
let stopPromise;

function waitForExit(child) {
  if (child.exitCode !== null || child.signalCode !== null) return Promise.resolve();
  return new Promise((resolve) => {
    const forceTimer = setTimeout(() => {
      if (child.exitCode === null && child.signalCode === null) {
        try {
          child.kill("SIGKILL");
        } catch (error) {
          if (error.code !== "ESRCH") console.error(error);
        }
      }
    }, 2_000);
    const abandonTimer = setTimeout(resolve, 4_000);
    child.once("exit", () => {
      clearTimeout(forceTimer);
      clearTimeout(abandonTimer);
      resolve();
    });
  });
}

function stop(exitCode = 0) {
  if (stopping) return stopPromise;
  stopping = true;
  for (const {child} of children) {
    if (!child.pid || child.exitCode !== null) continue;
    try {
      child.kill("SIGTERM");
    } catch (error) {
      if (error.code !== "ESRCH") console.error(error);
    }
  }
  stopPromise = Promise.all(children.map(({child}) => waitForExit(child)))
    .then(() => process.exit(exitCode));
  return stopPromise;
}

for (const {name, child} of children) {
  child.on("exit", (code, signal) => {
    if (stopping) return;
    console.error(`[${name}] exited (${signal ?? code ?? "unknown"}); stopping local stack.`);
    void stop(code ?? 1);
  });
}

process.on("SIGINT", () => void stop(130));
process.on("SIGTERM", () => void stop(143));
