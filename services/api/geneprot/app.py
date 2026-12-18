"""FastAPI application factory for the same-origin GeneProt API."""

from __future__ import annotations

import uvicorn
from fastapi import FastAPI, Request

from geneprot.repository import RunRepository
from geneprot.routes.demo import router as demo_router
from geneprot.routes.exports import router as exports_router
from geneprot.routes.results import router as results_router
from geneprot.routes.runs import router as runs_router
from geneprot.settings import Settings, load_local_env, local_env_file


def create_app(settings: Settings | None = None) -> FastAPI:
    configured = settings or Settings(_env_file=local_env_file())
    configured.ensure_runtime_directories()
    app = FastAPI(
        title="GeneProt Research API",
        version="0.2.0",
        description=(
            "Durable, provenance-aware API for archived and live GeneProt research runs. "
            "Outputs are provisional and are not clinical interpretations."
        ),
    )
    app.state.settings = configured
    app.state.repository = RunRepository(configured.database_path)
    app.include_router(runs_router)
    app.include_router(demo_router)
    app.include_router(results_router)
    app.include_router(exports_router)

    @app.middleware("http")
    async def security_headers(request: Request, call_next):
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["Referrer-Policy"] = "no-referrer"
        if request.url.path.startswith(("/api/runs", "/api/demo")):
            response.headers["Cache-Control"] = "no-store"
        return response

    return app


load_local_env()
app = create_app()


def main() -> None:
    settings = app.state.settings
    uvicorn.run(
        app,
        host=settings.api_host,
        port=settings.api_port,
        reload=False,
    )


if __name__ == "__main__":
    main()
