from uuid import uuid4

import structlog
from asgi_correlation_id.context import correlation_id
from fastapi import Request, Response
from opentelemetry import baggage
from opentelemetry import context as otel_context
from starlette.middleware.base import BaseHTTPMiddleware, RequestResponseEndpoint


__all__ = ["CorrelationIdMiddleware"]


class CorrelationIdMiddleware(BaseHTTPMiddleware):
    """Propagate an HTTP request ID through request-scoped contexts and headers."""

    async def dispatch(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        # 
        request_id = request.headers.get("X-Request-ID")
        if request_id is None:
            request_id = uuid4().hex

        correlation_token = correlation_id.set(request_id)
        structlog_tokens = structlog.contextvars.bind_contextvars(
            request_id=request_id
        )
        otel_token = otel_context.attach(
            baggage.set_baggage("request_id", request_id)
        )

        try:
            response = await call_next(request)
            response.headers["X-Request-ID"] = request_id
            return response
        finally:
            otel_context.detach(otel_token)
            structlog.contextvars.reset_contextvars(**structlog_tokens)
            correlation_id.reset(correlation_token)

    async def handle_http_request(
        self,
        request: Request,
        call_next: RequestResponseEndpoint,
    ) -> Response:
        # 
        return await self.dispatch(request, call_next)


# 
