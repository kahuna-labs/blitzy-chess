from pathlib import Path
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from starlette.responses import Response
from starlette.staticfiles import StaticFiles


class BuiltFrontendStaticRouter:
    """Registers built frontend routes for built-serving mode."""

    _FALLBACK_EXCLUDED_PREFIXES = (
        "/api",
        "/ws",
        "/metrics",
        "/health",
        "/assets",
    )

    def __init__(self) -> None:
        self._static_files: StaticFiles

    def configureBuiltServingRoutes(
        self,
        app: FastAPI,
        frontend_dist: Path,
    ) -> None:
        # The host registers backend routes before this router, so the SPA fallback is registered last.
        self._static_files = StaticFiles(
            directory=frontend_dist,
            check_dir=False,
        )

        async def serve_root(request: Request) -> Response:
            return await self.serveBuiltFrontendRequest(request)

        async def serve_asset(request: Request, asset_path: str) -> Response:
            return await self.serveBuiltFrontendRequest(request, asset_path)

        async def serve_spa_path(request: Request, spa_path: str) -> Response:
            return await self.serveSpaFallback(request)

        app.add_api_route(
            "/",
            serve_root,
            methods=["GET"],
            response_class=Response,
        )
        app.add_api_route(
            "/assets/{asset_path:path}",
            serve_asset,
            methods=["GET"],
            response_class=Response,
        )
        app.add_api_route(
            "/{spa_path:path}",
            serve_spa_path,
            methods=["GET"],
            response_class=Response,
        )

    async def serveBuiltFrontendRequest(
        self,
        request: Request,
        asset_path: Optional[str] = None,
    ) -> Response:
        # Serve only artifacts beneath the supplied frontend build directory using Starlette's file-serving behavior.
        relative_path = (
            f"assets/{asset_path}" if asset_path is not None else "index.html"
        )
        return await self._static_files.get_response(relative_path, request.scope)

    async def serveSpaFallback(self, request: Request) -> Response:
        # Backend routes and assets must not be served by the SPA fallback.
        path = request.url.path
        if any(
            path == prefix or path.startswith(f"{prefix}/")
            for prefix in self._FALLBACK_EXCLUDED_PREFIXES
        ):
            raise HTTPException(status_code=404)

        return await self._static_files.get_response("index.html", request.scope)


# 
