"""Orchestrates fetching + analysis + caching for ``/api/analyze`` and ``/api/file``."""

from __future__ import annotations

import asyncio
import json
from functools import lru_cache
from pathlib import Path

from app.config import Settings, get_settings
from app.schemas import AnalyzeRequest, AnalyzeResponse, FileResponse

from .analyzer import analyze_repository
from .analyzer.common import count_lines, display_language_for
from .repo_fetcher import RepoCache, RepoError, RepoMeta, fetch_description, make_repo_id, parse_repo_url, resolve_ref, validate_repo_id

MAX_FILE_BYTES = 100 * 1024
MAX_FILE_LINES = 2000
ANALYSIS_VERSION = 1


@lru_cache(maxsize=8)
def _cache_for(cache_dir: str, max_bytes: int) -> RepoCache:
    return RepoCache(Path(cache_dir), max_bytes)


def get_cache(settings: Settings | None = None) -> RepoCache:
    settings = settings or get_settings()
    return _cache_for(str(settings.REPO_CACHE_DIR), settings.max_repo_bytes)


def build_response(meta: RepoMeta, root: Path, include_tests: bool, max_files: int) -> AnalyzeResponse:
    graph = analyze_repository(root, include_tests=include_tests, max_files=max_files)
    return AnalyzeResponse(
        repo_id=meta.repo_id,
        owner=meta.owner,
        name=meta.name,
        repo_url=meta.repo_url,
        branch=meta.branch,
        commit_sha=meta.commit_sha,
        description=meta.description or graph.manifest_description,
        stats=graph.stats,
        nodes=graph.nodes,
        edges=graph.edges,
    )


async def analyze(request: AnalyzeRequest, settings: Settings | None = None) -> AnalyzeResponse:
    settings = settings or get_settings()
    cache = get_cache(settings)
    ref = parse_repo_url(request.repo_url)
    branch, sha = await resolve_ref(ref, request.branch)
    repo_id = make_repo_id(ref.owner, ref.repo, sha or branch)

    cached = cache.load_analysis_json(repo_id, request.include_tests)
    if cached is not None and cached.get("_v") == ANALYSIS_VERSION:
        cached.pop("_v", None)
        return AnalyzeResponse.model_validate(cached)

    async with cache.lock(repo_id):
        root = await cache.ensure_source(ref, repo_id, sha or branch, branch)
        meta = cache.read_meta(repo_id)
        if meta is None:
            meta = RepoMeta(
                repo_id=repo_id,
                owner=ref.owner,
                name=ref.repo,
                repo_url=ref.html_url,
                branch=branch,
                commit_sha=sha,
                description=await fetch_description(ref),
            )
            cache.write_meta(meta)
        response = await asyncio.to_thread(build_response, meta, root, request.include_tests, settings.MAX_ANALYZED_FILES)
        payload = response.model_dump(mode="json")
        payload["_v"] = ANALYSIS_VERSION

        cache.save_analysis_json(repo_id, request.include_tests, json.dumps(payload))
        return response


def load_analysis(repo_id: str, settings: Settings | None = None) -> AnalyzeResponse:
    """Load a previously computed analysis (prefers the variant including tests)."""
    validate_repo_id(repo_id)
    data = get_cache(settings).load_analysis_json(repo_id)
    if data is None:
        raise RepoError(404, "Repository has not been analyzed yet. Call /api/analyze first.")
    data.pop("_v", None)
    return AnalyzeResponse.model_validate(data)


def resolve_repo_file(repo_id: str, path: str, settings: Settings | None = None) -> tuple[Path, str]:
    """Return (absolute file path, normalized POSIX relative path), enforcing containment."""
    validate_repo_id(repo_id)
    cache = get_cache(settings)
    root = cache.source_dir(repo_id)
    if not root.is_dir():
        raise RepoError(404, "Repository is not cached. Call /api/analyze first.")
    raw = (path or "").replace("\\", "/").strip()
    if not raw or "\x00" in raw or raw.startswith("/") or ":" in raw or any(p == ".." for p in raw.split("/")):
        raise RepoError(400, "Invalid path.")
    root_resolved = root.resolve()
    resolved = (root_resolved / raw).resolve()
    if not resolved.is_relative_to(root_resolved):
        raise RepoError(403, "Path escapes the repository root.")
    if not resolved.exists():
        raise RepoError(404, f"File not found: {raw}")
    if not resolved.is_file():
        raise RepoError(400, f"Not a file: {raw}")
    return resolved, resolved.relative_to(root_resolved).as_posix()


def read_repo_file(repo_id: str, path: str, settings: Settings | None = None) -> FileResponse:
    resolved, rel = resolve_repo_file(repo_id, path, settings)
    data = resolved.read_bytes()
    total_text = data.decode("utf-8", errors="replace")
    total_lines = count_lines(total_text)
    truncated = False
    if len(data) > MAX_FILE_BYTES:
        data = data[:MAX_FILE_BYTES]
        truncated = True
    text = data.decode("utf-8", errors="ignore" if truncated else "replace")
    lines = text.splitlines(keepends=True)
    if len(lines) > MAX_FILE_LINES:
        text = "".join(lines[:MAX_FILE_LINES])
        truncated = True
    if b"\x00" in data[:8000]:
        text = "[binary file not shown]"
        truncated = True
    return FileResponse(
        repo_id=repo_id,
        path=rel,
        language=display_language_for(rel),
        lines=total_lines,
        truncated=truncated,
        content=text,
    )
