"""HTTP routes: everything lives under ``/api``."""

from __future__ import annotations

from fastapi import APIRouter, Header, HTTPException, Query

from app.config import get_settings
from app.schemas import (
    AnalyzeRequest,
    AnalyzeResponse,
    Example,
    ExamplesResponse,
    ExplainNodeRequest,
    ExplainNodeResponse,
    ExplainRepoRequest,
    ExplainRepoResponse,
    FileResponse,
    HealthResponse,
    ModelsResponse,
)
from app.services import explainer, repo_service
from app.services.repo_fetcher import RepoError

router = APIRouter(prefix="/api")

EXAMPLES = [
    Example(name="pallets/click", url="https://github.com/pallets/click", description="Composable command-line interface toolkit for Python."),
    Example(name="psf/requests", url="https://github.com/psf/requests", description="The classic, human-friendly Python HTTP library."),
    Example(name="fastapi/typer", url="https://github.com/fastapi/typer", description="Build CLIs from Python type hints, built on Click."),
    Example(name="encode/httpx", url="https://github.com/encode/httpx", description="Next-generation sync/async HTTP client for Python."),
]


def _http(exc: RepoError) -> HTTPException:
    return HTTPException(status_code=exc.status_code, detail=exc.detail)


@router.get("/health", response_model=HealthResponse)
async def health() -> HealthResponse:
    settings = get_settings()
    return HealthResponse(status="ok", llm_configured=settings.llm_configured, default_model=settings.GEMINI_MODEL)


@router.get("/examples", response_model=ExamplesResponse)
async def examples() -> ExamplesResponse:
    return ExamplesResponse(examples=EXAMPLES)


@router.get("/models", response_model=ModelsResponse)
async def models(
    x_gemini_api_key: str | None = Header(default=None, alias="X-Gemini-Api-Key"),
) -> ModelsResponse:
    return await explainer.list_available_models(x_gemini_api_key)


@router.post("/analyze", response_model=AnalyzeResponse)
async def analyze(request: AnalyzeRequest) -> AnalyzeResponse:
    try:
        return await repo_service.analyze(request)
    except RepoError as exc:
        raise _http(exc) from exc


@router.get("/file", response_model=FileResponse)
async def get_file(
    repo_id: str = Query(..., min_length=1, max_length=300),
    path: str = Query(..., min_length=1, max_length=1000),
) -> FileResponse:
    try:
        return repo_service.read_repo_file(repo_id, path)
    except RepoError as exc:
        raise _http(exc) from exc


@router.post("/explain/node", response_model=ExplainNodeResponse)
async def explain_node(
    request: ExplainNodeRequest,
    x_gemini_api_key: str | None = Header(default=None, alias="X-Gemini-Api-Key"),
) -> ExplainNodeResponse:
    try:
        return await explainer.explain_node(
            request.repo_id, request.path, request.model, x_gemini_api_key, refresh=request.refresh
        )
    except RepoError as exc:
        raise _http(exc) from exc


@router.post("/explain/repo", response_model=ExplainRepoResponse)
async def explain_repo(
    request: ExplainRepoRequest,
    x_gemini_api_key: str | None = Header(default=None, alias="X-Gemini-Api-Key"),
) -> ExplainRepoResponse:
    try:
        return await explainer.explain_repo(request.repo_id, request.model, x_gemini_api_key, refresh=request.refresh)
    except RepoError as exc:
        raise _http(exc) from exc
