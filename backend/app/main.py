"""FastAPI application factory. Run with: ``uvicorn app.main:app --reload`` from ``backend/``."""

from __future__ import annotations

import logging
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse as StarletteFileResponse
from fastapi.staticfiles import StaticFiles

from app.api.routes import router

FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"

logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")


def _mount_frontend(app: FastAPI, dist: Path) -> None:
    index = dist / "index.html"
    if not index.is_file():
        return
    dist_resolved = dist.resolve()
    assets = dist / "assets"
    if assets.is_dir():
        app.mount("/assets", StaticFiles(directory=assets), name="assets")

    @app.get("/{full_path:path}", include_in_schema=False)
    async def spa(full_path: str):
        if full_path == "api" or full_path.startswith("api/"):
            raise HTTPException(status_code=404, detail="Not Found")
        if full_path:
            candidate = (dist_resolved / full_path).resolve()
            if candidate.is_relative_to(dist_resolved) and candidate.is_file():
                return StarletteFileResponse(candidate)
        return StarletteFileResponse(index)


def create_app(frontend_dist: Path | None = FRONTEND_DIST) -> FastAPI:
    app = FastAPI(
        title="repo-explainer",
        version="0.1.0",
        description="Analyze a GitHub repository into an import graph and explain it with Gemini.",
    )
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["*"],
        allow_credentials=False,
        allow_methods=["*"],
        allow_headers=["*", "X-Gemini-Api-Key"],
    )
    app.include_router(router)
    if frontend_dist is not None:
        _mount_frontend(app, frontend_dist)
    return app


app = create_app()
