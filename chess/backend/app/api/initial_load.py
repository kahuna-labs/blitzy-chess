from fastapi import Request
from starlette.responses import JSONResponse

from backend.contracts.transport import (
    HttpJsonSerialization,
    InitialLoadResponseValidation,
)


__all__ = ["InitialLoadRouteHandler"]


class InitialLoadRouteHandler:
    """Serves the read-only initial-load response."""

    async def getInitialLoad(self, request: Request) -> JSONResponse:
        # 
        response: InitialLoadResponseValidation = {
            "statusCode": 200,
            "body": {"status": "ready"},
        }
        media_type: HttpJsonSerialization = "application/json"
        return JSONResponse(
            content=response["body"],
            status_code=response["statusCode"],
            media_type=media_type,
        )


# 
