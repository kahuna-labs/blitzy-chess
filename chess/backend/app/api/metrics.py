from __future__ import annotations

from fastapi import Request, Response
from prometheus_client import CONTENT_TYPE_LATEST

from backend.app.http.response_status import FastAPIResponseStatusAdapter
from backend.app.observability.instrumentation import (
    ObservabilityInstrumentationController,
)


__all__ = ["ObservabilityMetricsRouteHandler"]


class ObservabilityMetricsRouteHandler:
    def __init__(
        self,
        instrumentation_controller: ObservabilityInstrumentationController,
    ) -> None:
        self._instrumentation_controller = instrumentation_controller
        self._response_status_adapter = FastAPIResponseStatusAdapter()

    async def handle_metrics(self, request: Request) -> Response:
        # 
        try:
            exposition = (
                self._instrumentation_controller.generate_metrics_exposition()
            )
        except Exception:
            return self._response_status_adapter.emitSelectedStatus(
                Response(),
                500,
            )

        return Response(
            content=exposition,
            media_type=CONTENT_TYPE_LATEST,
        )


# 
