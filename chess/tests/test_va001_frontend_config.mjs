import assert from "node:assert/strict";
import {
  copyFileSync,
  mkdirSync,
  mkdtempSync,
  readFileSync,
  rmSync,
  symlinkSync,
  writeFileSync,
} from "node:fs";
import { createRequire } from "node:module";
import { tmpdir } from "node:os";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const repositoryRoot = resolve(dirname(fileURLToPath(import.meta.url)), "..");
const frontendRoot = join(repositoryRoot, "frontend");
const frontendRequire = createRequire(join(frontendRoot, "package.json"));
const typescript = frontendRequire("typescript");
const { Module } = frontendRequire("node:module");
const { loadConfigFromFile } = frontendRequire("vite");
const canonicalDocument = JSON.parse(
  readFileSync(join(repositoryRoot, "shared/config.json"), "utf8"),
);

function loadFrontendConfigurationClass() {
  const sourcePath = join(
    frontendRoot,
    "src/config/sharedRuntimeConfig.ts",
  );
  const source = readFileSync(sourcePath, "utf8");
  const compiled = typescript.transpileModule(source, {
    compilerOptions: {
      esModuleInterop: true,
      module: typescript.ModuleKind.CommonJS,
      target: typescript.ScriptTarget.ES2022,
    },
    fileName: sourcePath,
  });
  const loadedModule = new Module(sourcePath);
  loadedModule.filename = sourcePath;
  loadedModule.paths = Module._nodeModulePaths(dirname(sourcePath));
  loadedModule._compile(compiled.outputText, sourcePath);
  return loadedModule.exports.SharedRuntimeConfig_A;
}

const SharedRuntimeConfig_A = loadFrontendConfigurationClass();
const browserConfiguration = SharedRuntimeConfig_A.loadFrontendValues();
assert.deepEqual(browserConfiguration, {
  backendPort: 8000,
  frontendPort: 5173,
  viteBackendProxyPort: 8000,
  frontendWsApiBase: "ws://localhost:8000",
  selfPlayAiTier: "easy",
});
assert.equal(canonicalDocument.SELF_PLAY_APPLICATION_ADDRESS, null);

const viteOnlyConfiguration = SharedRuntimeConfig_A.loadFrontendValues(
  {
    ...canonicalDocument,
    FRONTEND_WS_API_BASE: null,
    SELF_PLAY_AI_TIER: null,
  },
  "vite",
);
assert.deepEqual(viteOnlyConfiguration, {
  backendPort: 8000,
  frontendPort: 5173,
  viteBackendProxyPort: 8000,
});

const browserInvalidDocuments = [
  ["non-object source", null],
  ["missing backend port", omit(canonicalDocument, "BACKEND_PORT")],
  ["null backend port", { ...canonicalDocument, BACKEND_PORT: null }],
  ["wrong backend port", { ...canonicalDocument, BACKEND_PORT: 8001 }],
  ["missing frontend port", omit(canonicalDocument, "FRONTEND_PORT")],
  ["wrong frontend port", { ...canonicalDocument, FRONTEND_PORT: 5174 }],
  ["wrong proxy port", { ...canonicalDocument, VITE_BACKEND_PROXY_PORT: 8001 }],
  ["null websocket base", { ...canonicalDocument, FRONTEND_WS_API_BASE: null }],
  ["malformed websocket base", { ...canonicalDocument, FRONTEND_WS_API_BASE: "ws://" }],
  ["unsupported websocket scheme", { ...canonicalDocument, FRONTEND_WS_API_BASE: "http://localhost:8000" }],
  ["missing tier", omit(canonicalDocument, "SELF_PLAY_AI_TIER")],
  ["unsupported tier", { ...canonicalDocument, SELF_PLAY_AI_TIER: "expert" }],
];

for (const [description, document] of browserInvalidDocuments) {
  assert.throws(
    () => SharedRuntimeConfig_A.loadFrontendValues(document, "browser"),
    undefined,
    description,
  );
}

for (const [description, document] of browserInvalidDocuments.slice(1, 7)) {
  assert.throws(
    () => SharedRuntimeConfig_A.loadFrontendValues(document, "vite"),
    undefined,
    `Vite scope rejects ${description}`,
  );
}

async function loadTemporaryViteConfiguration({
  configState,
  rawJson,
}) {
  const temporaryRoot = mkdtempSync(join(tmpdir(), "va001-vite-"));
  const temporaryFrontend = join(temporaryRoot, "frontend");
  const temporaryShared = join(temporaryRoot, "shared");
  mkdirSync(join(temporaryFrontend, "src/config"), { recursive: true });
  mkdirSync(temporaryShared, { recursive: true });
  copyFileSync(
    join(frontendRoot, "vite.config.ts"),
    join(temporaryFrontend, "vite.config.ts"),
  );
  copyFileSync(
    join(frontendRoot, "src/config/sharedRuntimeConfig.ts"),
    join(temporaryFrontend, "src/config/sharedRuntimeConfig.ts"),
  );
  symlinkSync(
    join(frontendRoot, "node_modules"),
    join(temporaryFrontend, "node_modules"),
    "dir",
  );

  const sharedConfigPath = join(temporaryShared, "config.json");
  if (configState === "directory") {
    mkdirSync(sharedConfigPath);
  } else if (configState !== "missing") {
    writeFileSync(sharedConfigPath, rawJson, "utf8");
  }

  try {
    const result = await loadConfigFromFile(
      { command: "serve", mode: "development" },
      join(temporaryFrontend, "vite.config.ts"),
      temporaryFrontend,
      "silent",
    );
    return result?.config;
  } finally {
    rmSync(temporaryRoot, { recursive: true, force: true });
  }
}

function omit(document, key) {
  const result = { ...document };
  delete result[key];
  return result;
}

const viteConfiguration = await loadTemporaryViteConfiguration({
  configState: "document",
  rawJson: JSON.stringify({
    ...canonicalDocument,
    SELF_PLAY_APPLICATION_ADDRESS: null,
  }),
});
assert.equal(viteConfiguration.server.port, 5173);
assert.equal(viteConfiguration.server.strictPort, true);
assert.equal(
  viteConfiguration.server.proxy["/ws/"].target,
  "http://localhost:8000",
);
assert.equal(viteConfiguration.server.proxy["/ws/"].ws, true);
assert.equal(
  viteConfiguration.server.proxy["/api/"].target,
  "http://localhost:8000",
);

const invalidViteInputs = [
  ["missing shared file", "missing", ""],
  ["unreadable shared path", "directory", ""],
  ["malformed JSON", "document", "{"],
  ["null document", "document", "null"],
  [
    "wrong backend port",
    "document",
    JSON.stringify({ ...canonicalDocument, BACKEND_PORT: 8001 }),
  ],
];

for (const [description, configState, rawJson] of invalidViteInputs) {
  await assert.rejects(
    () => loadTemporaryViteConfiguration({ configState, rawJson }),
    undefined,
    description,
  );
}

console.log("VA-001 browser and Vite configuration acceptance passed");
