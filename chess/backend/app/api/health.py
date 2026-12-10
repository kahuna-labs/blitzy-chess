from __future__ import annotations

from typing import TYPE_CHECKING

from fastapi import Request, Response
from fastapi.encoders import jsonable_encoder
from starlette.responses import JSONResponse

from backend.app.http.response_status import FastAPIResponseStatusAdapter

if TYPE_CHECKING:
    from backend.app.main import BackendApplicationProcess


__all__ = ["HealthRouteHandler"]


class HealthRouteHandler:
    """Serve the process-owned operational health information."""

    def __init__(
        self,
        backend_application_process: BackendApplicationProcess,
    ) -> None:
        self._backend_application_process = backend_application_process
        self._response_status_adapter = FastAPIResponseStatusAdapter()

    async def handle_health(self, request: Request) -> Response:
        return await self.get_health(request)

    async def get_health(self, request: Request) -> Response:
        try:
            health_information = (
                self._backend_application_process.get_health_information()
            )
            response = JSONResponse(
                content=jsonable_encoder(health_information),
            )
        except Exception:
            response = Response()
            return self._response_status_adapter.emitSelectedStatus(
                response,
                500,
            )

        return self._response_status_adapter.emitSelectedStatus(response, 200)


# 
