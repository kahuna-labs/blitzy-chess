import { defineConfig, type UserConfig } from "vite";
import sharedConfig from "../shared/config.json";
import { SharedRuntimeConfig_A } from "./src/config/sharedRuntimeConfig";
import type { FrontendClientRuntimeConfiguration } from "./src/types/clientRuntime";

const viteConfiguration: UserConfig = {};

export class ViteDevelopmentServer {
  configureProxy(
    configuration: Pick<
      FrontendClientRuntimeConfiguration,
      "backendPort" | "frontendPort" | "viteBackendProxyPort"
    >,
  ): void {
    if (configuration.viteBackendProxyPort !== configuration.backendPort) {
      throw new TypeError(
        "VITE_BACKEND_PROXY_PORT must match BACKEND_PORT.",
      );
    }

    const backendTarget = `http://localhost:${configuration.viteBackendProxyPort}`;

    //Configure the strict frontend listener and backend request proxies.
    viteConfiguration.server = {
      port: configuration.frontendPort,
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
    };
  }
}

export default defineConfig(() => {
  // Load the canonical Vite listener and proxy values before server setup.
  const configuration =
    SharedRuntimeConfig_A.loadFrontendValues(sharedConfig, "vite");

  new ViteDevelopmentServer().configureProxy(configuration);
  return viteConfiguration;
});
