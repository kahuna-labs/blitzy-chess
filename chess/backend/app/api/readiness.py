from collections.abc import Mapping

from fastapi import Request
from starlette.responses import JSONResponse

from backend.app.http.response_status import FastAPIResponseStatusAdapter
from backend.app.lifecycle import ApplicationLifecycleController
from backend.contracts.transport import ReadinessResponseValidation
from backend.models import BackendReadinessState


__all__ = ["ReadinessProbeInterface"]


_READINESS_RESPONSES: Mapping[
    BackendReadinessState,
    ReadinessResponseValidation,
] = {
    BackendReadinessState.READY: {
        "statusCode": 200,
        "body": {"status": "ready"},
    },
    BackendReadinessState.PENDING: {
        "statusCode": 503,
        "body": {"status": "pending"},
    },
    BackendReadinessState.FAILED: {
        "statusCode": 503,
        "body": {"status": "failed"},
    },
}


class ReadinessProbeInterface:
    """Serves the lifecycle-owned backend readiness state."""

    def __init__(
        self,
        lifecycle_controller: ApplicationLifecycleController,
        response_status_adapter: FastAPIResponseStatusAdapter,
    ) -> None:
        self._lifecycle_controller = lifecycle_controller
        self._response_status_adapter = response_status_adapter

    async def get_readiness(self, request: Request) -> JSONResponse:
        # 
        response_contract = _READINESS_RESPONSES[
            self._lifecycle_controller.getStartupStatus()
        ]
        response = JSONResponse(content=response_contract["body"])
        self._response_status_adapter.emitSelectedStatus(
            response,
            response_contract["statusCode"],
        )
        return response


# 
