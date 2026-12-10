# Backend Runtime Registration

Backend routes, middleware, instrumentation, and application lifespan must be registered before the application serves requests. Complete and validate registration before serving; missing, `None`, invalid, duplicate, or late mandatory participants must raise a runtime error. Do not treat successful process startup alone as proof that registration is complete.

## Registration surface: backend routes

Register these required participants and bind each declared boundary to its corresponding handler:

| Boundary | Required participant | Registration |
|---|---|---|
| `GET /health` | `HealthRouteHandler` | Register the HTTP handler for `GET /health`. |
| `GET /api/ready` | `ReadinessProbeInterface` | Bind with `app.add_api_route("/api/ready", readiness_probe_interface.get_readiness, methods=["GET"])`. |
| `GET /api/initial-load` | `InitialLoadRouteHandler` | Register the HTTP handler for `GET /api/initial-load`. |
| `GET /metrics` | `ObservabilityMetricsRouteHandler` | Register the HTTP handler for `GET /metrics`. |
| `POST /internal/otel/v1/traces` | `LocalOtlpTraceIngestRoute` | Register the HTTP handler for `POST /internal/otel/v1/traces`. |
| `/ws/game` | `WebSocketEndpointGame` | Register the WebSocket endpoint at `/ws/game`. |
| `/ws/multiplayer` | `WebSocketEndpointMultiplayer` | Register the WebSocket endpoint at `/ws/multiplayer`. |
| `/ws/observability` | `ObservabilityWebSocketEndpoint` | Register the WebSocket endpoint at `/ws/observability`. |

Register backend routes before built frontend static delivery. Verify that every listed path and method is reachable through its registered handler. Registration is incomplete if any required participant is absent, has the wrong type, is registered more than once, or is supplied after registration has completed.

## Registration surface: backend middleware and instrumentation

Install `CorrelationIdMiddleware` and configure `ObservabilityInstrumentationController` during application bootstrap. Configure development CORS using `SharedRuntimeConfig.backendCorsAllowedOrigin`. Exclude `LocalOtlpTraceIngestRoute` from automatic FastAPI instrumentation.

Verify the registered behavior, not just the presence of the middleware or instrumentation setup:

- HTTP requests accept the optional `X-Request-ID` request header and responses include an `X-Request-ID` header.
- Configured development CORS behavior matches the configured allowed origin.
- `GET /metrics` returns metrics exposition.
- Trace export reaches the local OTLP receiver.
- The OTLP receiver is excluded from automatic instrumentation.

## Registration surface: backend lifespan

Bind `ApplicationLifecycleController`’s startup operation as the FastAPI application lifespan callback before serving. The lifecycle controller delegates resource initialization to `AISearchRuntimeDependenciesDataAccessManager` using the validated backend runtime configuration.

Missing lifecycle registration prevents the declared startup initialization and readiness behavior; fail bootstrap rather than silently omitting the callback. Verify that readiness remains `pending` until initialization records `ready` or `failed`, and that `GET /api/ready` reflects the recorded state: HTTP 200 for `ready`, or HTTP 503 for `pending` or `failed`.
