"""Pydantic v2 models for the public API contract."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Role = Literal["entrypoint", "core", "api", "ui", "model", "util", "test", "config", "docs", "module"]
SymbolKind = Literal["class", "function", "interface", "variable"]
Direction = Literal["imports", "imported_by"]


class _Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


# ---------------------------------------------------------------- health / examples
class HealthResponse(_Model):
    status: Literal["ok"] = "ok"
    llm_configured: bool
    default_model: str


class Example(_Model):
    name: str
    url: str
    description: str


class ExamplesResponse(_Model):
    examples: list[Example]


# ---------------------------------------------------------------- models
class ModelInfo(_Model):
    id: str
    display_name: str
    description: str | None = None


class ModelsResponse(_Model):
    default_model: str
    recommended_model: str
    models: list[ModelInfo]


# ---------------------------------------------------------------- analyze
class AnalyzeRequest(BaseModel):
    repo_url: str = Field(min_length=1, max_length=500)
    branch: str | None = Field(default=None, max_length=255)
    include_tests: bool = True


class Symbol(_Model):
    name: str
    kind: SymbolKind
    line: int


class GraphNode(_Model):
    id: str
    label: str
    path: str
    directory: str
    language: str
    role: Role
    lines: int
    size_bytes: int
    in_degree: int
    out_degree: int
    symbols: list[Symbol]
    external_imports: list[str]
    summary_hint: str | None = None


class GraphEdge(_Model):
    id: str
    source: str
    target: str
    kind: Literal["import"] = "import"
    symbols: list[str]


class RepoStats(_Model):
    total_files: int
    total_edges: int
    total_lines: int
    languages: dict[str, int]
    external_dependencies: list[str]


class AnalyzeResponse(_Model):
    repo_id: str
    owner: str
    name: str
    repo_url: str
    branch: str
    commit_sha: str
    description: str | None = None
    stats: RepoStats
    nodes: list[GraphNode]
    edges: list[GraphEdge]


# ---------------------------------------------------------------- file
class FileResponse(_Model):
    repo_id: str
    path: str
    language: str
    lines: int
    truncated: bool
    content: str


# ---------------------------------------------------------------- explain
class ExplainNodeRequest(BaseModel):
    repo_id: str = Field(min_length=1, max_length=300)
    path: str = Field(min_length=1, max_length=1000)
    model: str | None = Field(default=None, max_length=100)
    refresh: bool = False


class Connection(_Model):
    related_path: str
    direction: Direction
    relationship: str


class ExplainNodeResponse(_Model):
    repo_id: str
    path: str
    purpose: str
    responsibilities: list[str]
    connections: list[Connection]
    architectural_notes: str
    cached: bool
    model: str


class ExplainRepoRequest(BaseModel):
    repo_id: str = Field(min_length=1, max_length=300)
    model: str | None = Field(default=None, max_length=100)
    refresh: bool = False


class PathReason(_Model):
    path: str
    why: str


class ReadingStep(_Model):
    step: int
    path: str
    reason: str


class ExplainRepoResponse(_Model):
    repo_id: str
    overview: str
    architecture_pattern: str
    key_entrypoints: list[PathReason]
    core_modules: list[PathReason]
    reading_order: list[ReadingStep]
    cached: bool
    model: str
