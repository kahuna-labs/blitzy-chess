import sharedConfig from "../../../shared/config.json";
import type { FrontendClientRuntimeConfiguration } from "../types/clientRuntime";
import type { AiDifficultyTier } from "../types/domain";

function requireConfigurationRecord(
  value: unknown,
): Record<string, unknown> {
  if (typeof value !== "object" || value === null || Array.isArray(value)) {
    throw new TypeError("Shared runtime configuration must be a JSON object.");
  }

  return value as Record<string, unknown>;
}

function requirePort(
  configuration: Record<string, unknown>,
  key: string,
): number {
  const value = configuration[key];

  if (
    typeof value !== "number" ||
    !Number.isInteger(value) ||
    value < 1 ||
    value > 65535
  ) {
    throw new TypeError(`${key} must be an integer port between 1 and 65535.`);
  }

  return value;
}

function requireWebSocketApiBase(
  configuration: Record<string, unknown>,
): string {
  const value = configuration["FRONTEND_WS_API_BASE"];

  if (typeof value !== "string" || value.length === 0) {
    throw new TypeError("FRONTEND_WS_API_BASE must be a non-empty WebSocket URL.");
  }

  const parsedUrl = new URL(value);

  if (parsedUrl.protocol !== "ws:" && parsedUrl.protocol !== "wss:") {
    throw new TypeError(
      "FRONTEND_WS_API_BASE must use the ws: or wss: protocol.",
    );
  }

  return value;
}

function requireSelfPlayAiTier(
  configuration: Record<string, unknown>,
): AiDifficultyTier {
  const value = configuration["SELF_PLAY_AI_TIER"];

  if (value === "easy" || value === "medium" || value === "hard") {
    return value;
  }

  throw new TypeError(
    "SELF_PLAY_AI_TIER must be easy, medium, or hard.",
  );
}

export class SharedRuntimeConfig_A {
  static loadFrontendValues(
    source: unknown,
    scope: "vite",
  ): Pick<
    FrontendClientRuntimeConfiguration,
    "backendPort" | "frontendPort" | "viteBackendProxyPort"
  >;

  static loadFrontendValues(
    source?: unknown,
    scope?: "browser",
  ): FrontendClientRuntimeConfiguration;

  static loadFrontendValues(
    source: unknown = sharedConfig,
    scope: "browser" | "vite" = "browser",
  ):
    | FrontendClientRuntimeConfiguration
    | Pick<
        FrontendClientRuntimeConfiguration,
        "backendPort" | "frontendPort" | "viteBackendProxyPort"
      > {
    // Validate the shared listener and proxy values for either consumer.
    const configuration = requireConfigurationRecord(source);
    const backendPort = requirePort(configuration, "BACKEND_PORT");
    const frontendPort = requirePort(configuration, "FRONTEND_PORT");
    const viteBackendProxyPort = requirePort(
      configuration,
      "VITE_BACKEND_PROXY_PORT",
    );

    if (frontendPort !== 5173) {
      throw new TypeError("FRONTEND_PORT must be 5173.");
    }

    if (viteBackendProxyPort !== 8000) {
      throw new TypeError("VITE_BACKEND_PROXY_PORT must be 8000.");
    }

    if (viteBackendProxyPort !== backendPort) {
      throw new TypeError(
        "VITE_BACKEND_PROXY_PORT must match BACKEND_PORT.",
      );
    }

    const viteValues = { backendPort, frontendPort, viteBackendProxyPort };
    if (scope === "vite") {
      return viteValues;
    }

    const frontendWsApiBase = requireWebSocketApiBase(configuration);
    const selfPlayAiTier = requireSelfPlayAiTier(configuration);

    return {
      ...viteValues,
      frontendWsApiBase,
      selfPlayAiTier,
    };
  }
}

// 
