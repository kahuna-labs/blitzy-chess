import { defineConfig } from "vite";
import sharedConfig from "../shared/config.json";
import { SharedRuntimeConfig_A } from "./src/config/sharedRuntimeConfig";

const frontendConfig = SharedRuntimeConfig_A.loadFrontendValues(sharedConfig);
const backendTarget = `http://localhost:${frontendConfig.viteBackendProxyPort}`;

export default defineConfig({
  server: {
    port: frontendConfig.frontendPort,
    strictPort: true,
    proxy: {
      "/ws/": {
        target: backendTarget,
        ws: true,
      },
      "/api/": {
        target: backendTarget,
      },
    },
  },
});
