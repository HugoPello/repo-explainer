"""Gemini-powered explanations for single files and whole repositories."""

from __future__ import annotations

import hashlib
import json
import logging
import re
from collections import Counter
from pathlib import Path, PurePosixPath
from typing import Literal

from fastapi import HTTPException
from google import genai
from google.genai import types
from google.genai.errors import APIError
from pydantic import BaseModel, Field, ValidationError

from app.config import Settings, get_settings
from app.schemas import (
    AnalyzeResponse,
    Connection,
    ExplainNodeResponse,
    ExplainRepoResponse,
    GraphNode,
    ModelInfo,
    ModelsResponse,
    PathReason,
    ReadingStep,
)

from .repo_fetcher import RepoError
from .repo_service import get_cache, load_analysis

logger = logging.getLogger(__name__)

MAX_PROMPT_SOURCE_CHARS = 30_000
MAX_PROMPT_SOURCE_LINES = 800
_MODEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._\-/]{0,99}$")

SYSTEM_INSTRUCTION = (
    "You are a senior software architect helping a developer understand an unfamiliar codebase. "
    "Be concrete and specific to the code you are shown; never invent files, functions or paths. "
    "Only reference file paths that appear in the provided context. Keep prose concise and plain."
)


# --------------------------------------------------------------------------- LLM schemas
class _LLMConnection(BaseModel):
    related_path: str
    direction: Literal["imports", "imported_by"]
    relationship: str = Field(description="One sentence on what flows between the two files.")


class _LLMNodeExplanation(BaseModel):
    purpose: str = Field(description="2-3 sentences: what this file is for.")
    responsibilities: list[str] = Field(description="3-6 short bullet points.")
    connections: list[_LLMConnection]
    architectural_notes: str = Field(description="Design patterns, coupling, gotchas, where it sits in the architecture.")


class _LLMPathReason(BaseModel):
    path: str
    why: str


class _LLMReadingStep(BaseModel):
    step: int
    path: str
    reason: str


class _LLMRepoExplanation(BaseModel):
    overview: str = Field(description="One or two paragraphs describing what the project does and how it is organised.")
    architecture_pattern: str = Field(description="Name and short justification of the dominant architecture pattern.")
    key_entrypoints: list[_LLMPathReason]
    core_modules: list[_LLMPathReason]
    reading_order: list[_LLMReadingStep] = Field(description="5-10 files a newcomer should read, in order.")


# --------------------------------------------------------------------------- client / cache
def create_client(api_key: str):
    return genai.Client(api_key=api_key)


# Indirection so tests can substitute a fake client.
client_factory = create_client

_memory_cache: dict[str, dict] = {}


def clear_cache() -> None:
    _memory_cache.clear()


def _cache_key(repo_id: str, subject: str, model: str) -> str:
    return f"{repo_id}::{subject}::{model}"


def _disk_path(repo_id: str, key: str, settings: Settings) -> Path:
    digest = hashlib.sha256(key.encode("utf-8")).hexdigest()[:32]
    return get_cache(settings).repo_dir(repo_id) / "explanations" / f"{digest}.json"


def _cache_get(repo_id: str, key: str, settings: Settings) -> dict | None:
    if key in _memory_cache:
        return _memory_cache[key]
    try:
        data = json.loads(_disk_path(repo_id, key, settings).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    _memory_cache[key] = data
    return data


def _cache_put(repo_id: str, key: str, data: dict, settings: Settings) -> None:
    _memory_cache[key] = data
    try:
        path = _disk_path(repo_id, key, settings)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(data), encoding="utf-8")
    except OSError as exc:  # pragma: no cover - disk cache is best effort
        logger.debug("Could not persist explanation cache: %s", exc)


_KEY_ENV_PREFIXES = ("gemini_api_key", "google_api_key")


def _sanitize_api_key(raw: str) -> str:
    """Normalise a pasted API key: drop ``NAME=`` prefixes, ``Bearer``, surrounding quotes and whitespace."""
    key = (raw or "").strip()
    name, sep, rhs = key.partition("=")
    if sep and name.strip().lower() in _KEY_ENV_PREFIXES:
        key = rhs.strip()
    if key[:7].lower() == "bearer ":
        key = key[7:].strip()
    if len(key) >= 2 and key[0] == key[-1] and key[0] in ("'", '"'):
        key = key[1:-1].strip()
    return key


def resolve_api_key(header_key: str | None, settings: Settings) -> str:
    key = _sanitize_api_key(header_key or "") or _sanitize_api_key(settings.GEMINI_API_KEY or "")
    if not key:
        raise HTTPException(
            status_code=400,
            detail=(
                "No Gemini API key configured. Set GEMINI_API_KEY in a .env file (project root or backend/) "
                "and restart the server, or enter your API key in the UI settings (sent as the X-Gemini-Api-Key header)."
            ),
        )
    if any(ch.isspace() or not ch.isprintable() or not ch.isascii() for ch in key):
        raise HTTPException(
            status_code=400,
            detail="Malformed Gemini API key: remove spaces, quotes, or line breaks and paste only the raw AIza... key.",
        )
    return key


def resolve_model(model: str | None, settings: Settings) -> str:
    m = (model or "").strip() or settings.GEMINI_MODEL
    if not _MODEL_RE.match(m):
        raise HTTPException(status_code=400, detail=f"Invalid model name: {m!r}")
    return m


def _map_api_error(exc: APIError, model: str | None = None) -> HTTPException:
    code = getattr(exc, "code", None) or 0
    message = (getattr(exc, "message", None) or str(exc) or "").strip()
    lower = message.lower()
    logger.warning(
        "Gemini upstream error (model=%s, code=%s, status=%s): %s",
        model or "n/a", code, getattr(exc, "status", None), message,
    )
    if (
        code == 401
        or (code == 400 and ("api key" in lower or "api_key" in lower))
        or (code == 403 and any(tok in lower for tok in ("api key", "api_key", "unregistered callers", "leaked")))
    ):
        return HTTPException(status_code=401, detail=f"Gemini rejected the API key: {message}")
    if code == 403:
        suffix = f" for model {model}" if model else ""
        return HTTPException(status_code=403, detail=f"Gemini permission denied{suffix}: {message}")
    if code == 404:
        return HTTPException(status_code=422, detail=f"Gemini model not found or not supported: {message}")
    if code == 429:
        return HTTPException(status_code=429, detail=f"Gemini rate limit or quota exceeded: {message}")
    if code == 400:
        return HTTPException(status_code=400, detail=f"Gemini rejected the request: {message}")
    return HTTPException(status_code=502, detail=f"Gemini API error ({code}): {message}")


def _generation_config(model: str, schema: type[BaseModel]) -> types.GenerateContentConfig:
    # No temperature: Gemini 3.x+ structured output is tuned for the model default.
    kwargs: dict = {
        "system_instruction": SYSTEM_INSTRUCTION,
        "response_mime_type": "application/json",
        "response_schema": schema,
    }
    if model.startswith(("gemini-3.8", "gemini-4")):
        # Keep interactive latency low on thinking models.
        kwargs["thinking_config"] = types.ThinkingConfig(thinking_level=types.ThinkingLevel.LOW)
    return types.GenerateContentConfig(**kwargs)


async def _generate(api_key: str, model: str, prompt: str, schema: type[BaseModel]) -> BaseModel:
    try:
        client = client_factory(api_key)
        response = await client.aio.models.generate_content(
            model=model,
            contents=prompt,
            config=_generation_config(model, schema),
        )
    except APIError as exc:
        raise _map_api_error(exc, model=model) from exc
    except HTTPException:
        raise
    except Exception as exc:  # network errors, client construction errors, ...
        logger.exception("Gemini call failed")
        raise HTTPException(status_code=502, detail=f"Failed to reach Gemini: {exc}") from exc

    parsed = getattr(response, "parsed", None)
    if isinstance(parsed, schema):
        return parsed
    if isinstance(parsed, dict):
        try:
            return schema.model_validate(parsed)
        except ValidationError:
            pass
    text = getattr(response, "text", None) or ""
    try:
        return schema.model_validate_json(_strip_fences(text))
    except ValidationError as exc:
        raise HTTPException(status_code=502, detail="Gemini returned a response that could not be parsed.") from exc


def _strip_fences(text: str) -> str:
    t = text.strip()
    m = re.match(r"^```(?:json)?\s*(.*?)\s*```$", t, re.S)
    return m.group(1) if m else t


def _load(repo_id: str, settings: Settings) -> AnalyzeResponse:
    try:
        return load_analysis(repo_id, settings)
    except RepoError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc


# --------------------------------------------------------------------------- node
def _read_source(repo_id: str, path: str, settings: Settings) -> tuple[str, bool]:
    root = get_cache(settings).source_dir(repo_id).resolve()
    full = (root / path).resolve()
    if not full.is_relative_to(root) or not full.is_file():
        return "", False
    text = full.read_bytes()[: MAX_PROMPT_SOURCE_CHARS * 2].decode("utf-8", errors="ignore")
    truncated = False
    lines = text.splitlines()
    if len(lines) > MAX_PROMPT_SOURCE_LINES:
        lines, truncated = lines[:MAX_PROMPT_SOURCE_LINES], True
    text = "\n".join(lines)
    if len(text) > MAX_PROMPT_SOURCE_CHARS:
        text, truncated = text[:MAX_PROMPT_SOURCE_CHARS], True
    return text, truncated


def _hint(node: GraphNode | None) -> str:
    if node is None:
        return ""
    bits = [f"role={node.role}"]
    if node.summary_hint:
        bits.append(f'hint="{node.summary_hint}"')
    return ", ".join(bits)


def build_node_prompt(analysis: AnalyzeResponse, node: GraphNode, source: str, truncated: bool) -> tuple[str, set[str], set[str]]:
    by_path = {n.path: n for n in analysis.nodes}
    imports = [e for e in analysis.edges if e.source == node.path][:40]
    imported_by = [e for e in analysis.edges if e.target == node.path][:40]
    symbols = ", ".join(f"{s.kind} {s.name} (L{s.line})" for s in node.symbols[:40]) or "none detected"
    imp_lines = "\n".join(
        f"- {e.target} [uses: {', '.join(e.symbols) or 'module'}] {_hint(by_path.get(e.target))}" for e in imports
    ) or "- (none)"
    by_lines = "\n".join(
        f"- {e.source} [uses: {', '.join(e.symbols) or 'module'}] {_hint(by_path.get(e.source))}" for e in imported_by
    ) or "- (none)"
    prompt = f"""Explain the file `{node.path}` from the repository {analysis.owner}/{analysis.name}.
Repository description: {analysis.description or 'n/a'}

File facts:
- language: {node.language}
- detected role: {node.role}
- lines: {node.lines}
- symbols: {symbols}
- external packages used: {', '.join(node.external_imports) or 'none'}

This file IMPORTS these repository files (direction "imports"):
{imp_lines}

These repository files IMPORT this file (direction "imported_by"):
{by_lines}

Source code{' (truncated)' if truncated else ''}:
```{node.language}
{source}
```

Return JSON. In `connections`, describe the most important relationships, using ONLY the paths listed above
with the matching direction."""
    return prompt, {e.target for e in imports}, {e.source for e in imported_by}


async def explain_node(
    repo_id: str,
    path: str,
    model: str | None,
    api_key_header: str | None,
    settings: Settings | None = None,
    *,
    refresh: bool = False,
) -> ExplainNodeResponse:
    """Explain one file. ``refresh=True`` bypasses the cache and overwrites it with a fresh answer."""
    settings = settings or get_settings()
    analysis = _load(repo_id, settings)
    norm = path.replace("\\", "/").strip().removeprefix("./")
    node = next((n for n in analysis.nodes if n.path == norm), None)
    if node is None:
        raise HTTPException(status_code=404, detail=f"File not found in analysis graph: {path}")
    effective_model = resolve_model(model, settings)
    key = _cache_key(repo_id, f"node:{node.path}", effective_model)
    cached = None if refresh else _cache_get(repo_id, key, settings)
    if cached is not None:
        return ExplainNodeResponse(**cached, cached=True)

    api_key = resolve_api_key(api_key_header, settings)
    source, truncated = _read_source(repo_id, node.path, settings)
    prompt, imports, imported_by = build_node_prompt(analysis, node, source, truncated)
    result = await _generate(api_key, effective_model, prompt, _LLMNodeExplanation)
    assert isinstance(result, _LLMNodeExplanation)

    connections: list[Connection] = []
    seen: set[tuple[str, str]] = set()
    for c in result.connections:
        rp = c.related_path.replace("\\", "/").strip().strip("`")
        direction = c.direction
        if direction == "imports" and rp not in imports and rp in imported_by:
            direction = "imported_by"
        elif direction == "imported_by" and rp not in imported_by and rp in imports:
            direction = "imports"
        if rp not in imports | imported_by or (rp, direction) in seen:
            continue
        seen.add((rp, direction))
        connections.append(Connection(related_path=rp, direction=direction, relationship=c.relationship.strip()))

    payload = {
        "repo_id": repo_id,
        "path": node.path,
        "purpose": result.purpose.strip(),
        "responsibilities": [r.strip() for r in result.responsibilities if r.strip()],
        "connections": [c.model_dump() for c in connections],
        "architectural_notes": result.architectural_notes.strip(),
        "model": effective_model,
    }
    _cache_put(repo_id, key, payload, settings)
    return ExplainNodeResponse(**payload, cached=False)


# --------------------------------------------------------------------------- repo
def _readme_excerpt(repo_id: str, settings: Settings, limit: int = 4000) -> str:
    root = get_cache(settings).source_dir(repo_id)
    if not root.is_dir():
        return ""
    for child in sorted(root.iterdir()):
        if child.is_file() and child.name.lower().startswith("readme"):
            try:
                return child.read_bytes()[: limit * 2].decode("utf-8", errors="ignore")[:limit]
            except OSError:
                return ""
    return ""


def build_repo_prompt(analysis: AnalyzeResponse, readme: str) -> str:
    stats = analysis.stats
    dirs = Counter()
    for n in analysis.nodes:
        parts = PurePosixPath(n.path).parts[:-1]
        dirs["/".join(parts[:2]) or "(root)"] += 1
    dir_lines = "\n".join(f"- {d}: {c} files" for d, c in dirs.most_common(40))
    entry = [n for n in analysis.nodes if n.role == "entrypoint"][:20]
    entry_lines = "\n".join(f"- {n.path} ({n.summary_hint or 'no hint'})" for n in entry) or "- (none detected)"
    hubs = sorted(analysis.nodes, key=lambda n: (-n.in_degree, n.path))[:15]
    hub_lines = "\n".join(
        f"- {n.path}: in_degree={n.in_degree}, out_degree={n.out_degree}, role={n.role}, "
        f"symbols=[{', '.join(s.name for s in n.symbols[:8])}] {('hint=' + repr(n.summary_hint)) if n.summary_hint else ''}"
        for n in hubs
    )
    roles = Counter(n.role for n in analysis.nodes)
    all_paths = "\n".join(f"- {n.path} ({n.role})" for n in sorted(analysis.nodes, key=lambda n: (-n.in_degree, n.path))[:250])
    return f"""Explain the architecture of the GitHub repository {analysis.owner}/{analysis.name} (branch {analysis.branch}).
Description: {analysis.description or 'n/a'}

Stats: {stats.total_files} analyzed files, {stats.total_edges} internal import edges, {stats.total_lines} lines.
Languages: {json.dumps(stats.languages)}
Roles: {json.dumps(dict(roles))}
External dependencies: {', '.join(stats.external_dependencies[:60]) or 'none'}

Directory overview:
{dir_lines}

Detected entrypoints:
{entry_lines}

Hub modules ranked by in-degree (most imported first):
{hub_lines}

Files available (use ONLY these exact paths in your answer):
{all_paths}

README excerpt:
\"\"\"
{readme}
\"\"\"

Return JSON with an overview, the architecture pattern, key entrypoints, core modules, and a reading order of 5-10 files
for a newcomer (step numbers starting at 1)."""


async def explain_repo(
    repo_id: str,
    model: str | None,
    api_key_header: str | None,
    settings: Settings | None = None,
    *,
    refresh: bool = False,
) -> ExplainRepoResponse:
    """Explain the whole repository. ``refresh=True`` bypasses the cache and overwrites it."""
    settings = settings or get_settings()
    analysis = _load(repo_id, settings)
    effective_model = resolve_model(model, settings)
    key = _cache_key(repo_id, "repo", effective_model)
    cached = None if refresh else _cache_get(repo_id, key, settings)
    if cached is not None:
        return ExplainRepoResponse(**cached, cached=True)

    api_key = resolve_api_key(api_key_header, settings)
    prompt = build_repo_prompt(analysis, _readme_excerpt(repo_id, settings))
    result = await _generate(api_key, effective_model, prompt, _LLMRepoExplanation)
    assert isinstance(result, _LLMRepoExplanation)

    known = {n.path for n in analysis.nodes}

    def clean(p: str) -> str:
        return p.replace("\\", "/").strip().strip("`").removeprefix("./")

    def reasons(items: list[_LLMPathReason]) -> list[PathReason]:
        out, seen = [], set()
        for it in items:
            p = clean(it.path)
            if p in known and p not in seen:
                seen.add(p)
                out.append(PathReason(path=p, why=it.why.strip()))
        return out

    steps: list[ReadingStep] = []
    seen_steps: set[str] = set()
    for it in sorted(result.reading_order, key=lambda s: s.step):
        p = clean(it.path)
        if p in known and p not in seen_steps:
            seen_steps.add(p)
            steps.append(ReadingStep(step=len(steps) + 1, path=p, reason=it.reason.strip()))

    payload = {
        "repo_id": repo_id,
        "overview": result.overview.strip(),
        "architecture_pattern": result.architecture_pattern.strip(),
        "key_entrypoints": [r.model_dump() for r in reasons(result.key_entrypoints)],
        "core_modules": [r.model_dump() for r in reasons(result.core_modules)],
        "reading_order": [s.model_dump() for s in steps],
        "model": effective_model,
    }
    _cache_put(repo_id, key, payload, settings)
    return ExplainRepoResponse(**payload, cached=False)


# --------------------------------------------------------------------------- model listing
_MODEL_PREFERENCE = (
    "gemini-4-hydrogen",
    "gemini-3.8-flash",
    "gemini-3.7-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash",
    "gemini-3.5-flash-lite",
    "gemini-flash-latest",
)
_EXCLUDED_MODEL_TOKENS = ("tts", "embedding", "imagen", "veo", "aqa", "audio", "robotics", "computer-use", "bisect")


async def list_available_models(api_key_header: str | None, settings: Settings | None = None) -> ModelsResponse:
    """List text-generation models usable for explanations with the caller's API key."""
    settings = settings or get_settings()
    api_key = resolve_api_key(api_key_header, settings)
    found: dict[str, ModelInfo] = {}
    try:
        client = client_factory(api_key)
        pager = await client.aio.models.list(config={"page_size": 100})
        async for m in pager:
            if "generateContent" not in (getattr(m, "supported_actions", None) or []):
                continue
            model_id = (getattr(m, "name", None) or "").removeprefix("models/")
            if not model_id.startswith(("gemini-", "gemma-")) or model_id in found:
                continue
            if any(tok in model_id.lower() for tok in _EXCLUDED_MODEL_TOKENS):
                continue
            found[model_id] = ModelInfo(
                id=model_id,
                display_name=getattr(m, "display_name", None) or model_id,
                description=getattr(m, "description", None) or None,
            )
    except APIError as exc:
        raise _map_api_error(exc) from exc
    except HTTPException:
        raise
    except Exception as exc:
        logger.exception("Listing Gemini models failed")
        raise HTTPException(status_code=502, detail=f"Failed to list Gemini models: {exc}") from exc

    preference = list(dict.fromkeys((settings.GEMINI_MODEL, *_MODEL_PREFERENCE)))
    rank = {mid: i for i, mid in enumerate(preference)}
    models = sorted(found.values(), key=lambda mi: (rank.get(mi.id, len(rank)), mi.id))
    ids = [mi.id for mi in models]
    recommended = next((mid for mid in preference if mid in found), ids[0] if ids else settings.GEMINI_MODEL)
    return ModelsResponse(default_model=settings.GEMINI_MODEL, recommended_model=recommended, models=models)
