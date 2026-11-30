"""Static analysis entry point: repository directory -> dependency graph."""

from __future__ import annotations

import logging
import os
from dataclasses import dataclass
from pathlib import Path

from app.schemas import GraphEdge, GraphNode, RepoStats

from .common import IGNORED_DIRS, FileAnalysis, discover_source_files, language_for, prioritize
from .graph_builder import _is_manifest, build_graph, collect_dependencies
from .jsts_analyzer import JS_TS_SUFFIXES, JsModuleResolver, analyze_jsts_file
from .polyglot_analyzer import POLYGLOT_LANGUAGES, PolyglotIndex, analyze_polyglot_file
from .python_analyzer import PythonModuleIndex, analyze_python_file

logger = logging.getLogger(__name__)

__all__ = ["GraphResult", "analyze_repository"]

_SPECIAL_FILES = {"tsconfig.json", "jsconfig.json", "go.mod", "pubspec.yaml", "Cargo.toml"}


@dataclass
class GraphResult:
    nodes: list[GraphNode]
    edges: list[GraphEdge]
    stats: RepoStats
    manifest_description: str | None = None


def _find_project_files(root: Path) -> tuple[list[str], list[str]]:
    """Return (special config files, dependency manifests) as POSIX relative paths."""
    special: list[str] = []
    manifests: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(d for d in dirnames if d not in IGNORED_DIRS and not d.startswith("."))
        rel_dir = Path(dirpath).relative_to(root)
        for name in filenames:
            rel = (rel_dir / name).as_posix()
            if name in _SPECIAL_FILES:
                special.append(rel)
            if _is_manifest(name):
                manifests.append(rel)
    return sorted(special), sorted(manifests)


def analyze_repository(root: Path, include_tests: bool = True, max_files: int = 600) -> GraphResult:
    root = root.resolve()
    files = prioritize(discover_source_files(root, include_tests=include_tests), max_files)
    special, manifests = _find_project_files(root)

    py_index = PythonModuleIndex(files)
    js_files = [f for f in files if f.lower().endswith(JS_TS_SUFFIXES)]
    js_resolver = JsModuleResolver(
        root, js_files, [s for s in special if s.endswith(("tsconfig.json", "jsconfig.json"))]
    )
    poly_files = [f for f in files if language_for(f) in POLYGLOT_LANGUAGES]
    poly_index = PolyglotIndex(root, poly_files)
    for s in special:
        if s.endswith(("go.mod", "pubspec.yaml", "Cargo.toml")):
            poly_index.register_manifest(s)

    analyses: list[FileAnalysis] = []
    for path in files:
        language = language_for(path)
        try:
            if language == "python":
                analyses.append(analyze_python_file(root, path, py_index))
            elif language in ("javascript", "typescript"):
                analyses.append(analyze_jsts_file(root, path, js_resolver))
            elif language in POLYGLOT_LANGUAGES:
                analyses.append(analyze_polyglot_file(root, path, language, poly_index))
        except (OSError, ValueError, RecursionError) as exc:  # pragma: no cover - defensive
            logger.warning("Failed to analyze %s: %s", path, exc)

    dependencies, description = collect_dependencies(root, manifests)
    nodes, edges, stats = build_graph(analyses, dependencies)
    return GraphResult(nodes=nodes, edges=edges, stats=stats, manifest_description=description)
