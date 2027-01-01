"""FastAPI app wiring: routes, CORS, structured JSON logging, background scan loop.

Mount order: the API router (which brings in FastAPI's own `/docs`/`/openapi.json`)
is included on a bare `FastAPI()` app with nothing else mounted. The built frontend's
static files are mounted *after* this include — `/assets` as a `StaticFiles` mount
for Vite's hashed JS/CSS bundle, plus an explicit SPA-fallback catch-all route for
everything else (never a single wildcard `app.mount("/", ...)` that could shadow
`/api/*`, `/docs`, or `/openapi.json`) — so the static mount never shadows those.
The frontend mount only happens if the configured `frontend_dist_path`
directory actually exists, so local dev (`uvicorn --reload` from `backend/`, no
frontend build present) is unaffected.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import sys
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import structlog
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from sse_starlette.sse import EventSourceResponse

from eksplain.api.routes import router as api_router
from eksplain.api.screens import router as screens_router
from eksplain.api.sse import events_response
from eksplain.config import settings
from eksplain.eks_detect import apply_eks_defaults
from eksplain.runner import scan_loop, store


def _configure_logging() -> None:
    logging.basicConfig(format="%(message)s", stream=sys.stdout, level=logging.INFO)
    structlog.configure(
        processors=[
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.add_log_level,
            structlog.processors.JSONRenderer(),
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
    )


_configure_logging()


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    apply_eks_defaults(settings)
    task = asyncio.create_task(scan_loop())
    try:
        yield
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task


app = FastAPI(title="eksplain", version=settings.version, lifespan=lifespan)

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

app.include_router(api_router)
app.include_router(screens_router)


@app.get("/api/events")
async def get_events() -> EventSourceResponse:
    return events_response(store)


def _mount_frontend(fastapi_app: FastAPI, dist_path: str) -> None:
    """Serve the built frontend (Vite's `dist/`, renamed `frontend-dist/` in the
    Docker image) if it exists. Added after every `/api/*` route
    and FastAPI's own `/docs`/`/openapi.json` (already registered above), so this
    never shadows them — Starlette matches routes in registration order.

    `/assets` is mounted as a dedicated `StaticFiles` directory (Vite's hashed JS/CSS
    bundle, served with correct content-types/caching). Everything else falls through
    to a catch-all route: an exact on-disk file (e.g. a root-level favicon) is served
    directly, anything else (client-side routes like `/findings`) serves `index.html`
    so React Router's client-side routing works on refresh/direct navigation.
    """
    dist = Path(dist_path)
    if not dist.is_dir():
        return

    index_html = dist / "index.html"
    if not index_html.is_file():
        return

    assets_dir = dist / "assets"
    if assets_dir.is_dir():
        fastapi_app.mount("/assets", StaticFiles(directory=assets_dir), name="frontend-assets")

    dist_resolved = dist.resolve()

    @fastapi_app.get("/{full_path:path}", include_in_schema=False)
    async def spa_fallback(full_path: str) -> FileResponse:
        candidate = (dist / full_path).resolve()
        is_within_dist = candidate == dist_resolved or dist_resolved in candidate.parents
        if full_path and is_within_dist and candidate.is_file():
            return FileResponse(candidate)
        return FileResponse(index_html)


_mount_frontend(app, settings.frontend_dist_path)
