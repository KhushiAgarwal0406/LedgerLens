"""LedgerLens API.

Run:  uvicorn app.main:app --reload        (from backend/)
Docs: http://localhost:8000/docs (OpenAPI)
"""

from __future__ import annotations

import logging
import time
from pathlib import Path

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from app import errors
from app.config import get_settings
from app.routes import accounts, analytics, cases, dashboard, fraud, graph, meta, transactions

log = logging.getLogger("ledgerlens.request")


def create_app() -> FastAPI:
    settings = get_settings()
    logging.basicConfig(level=settings.log_level, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    app = FastAPI(
        title="LedgerLens API",
        version="1.0.0",
        description=("Explainable financial fraud detection and transaction intelligence. "
                     "Risk scores are indicators for review, not determinations of fraud. "
                     "The synthetic dataset is simulated; only Elliptic results are a real benchmark."),
    )
    app.add_middleware(CORSMiddleware, allow_origins=settings.cors_origins, allow_credentials=False,
                       allow_methods=["GET", "POST", "PATCH", "DELETE"], allow_headers=["*"])

    @app.middleware("http")
    async def access_log(request: Request, call_next):
        t0 = time.perf_counter()
        response = await call_next(request)
        # log the route *template*, never concrete account / transaction ids
        route = request.scope.get("route")
        log.info("%s %s -> %d (%.1f ms)", request.method, getattr(route, "path", "<unmatched>"),
                 response.status_code, (time.perf_counter() - t0) * 1e3)
        return response

    errors.install(app)
    for r in (meta, dashboard, transactions, accounts, graph, fraud, analytics, cases):
        app.include_router(r.router)

    # serve the built frontend (single-container deployment) when present
    dist = Path(__file__).resolve().parents[2] / "frontend" / "dist"
    if dist.is_dir():
        app.mount("/assets", StaticFiles(directory=dist / "assets"), name="assets")

        @app.get("/{full_path:path}", include_in_schema=False)
        def spa(full_path: str):
            if full_path.startswith("api/"):
                raise errors.ApiError(404, "not_found", "Unknown API route")
            f = dist / full_path
            return FileResponse(f if full_path and f.is_file() else dist / "index.html")

    return app


app = create_app()
