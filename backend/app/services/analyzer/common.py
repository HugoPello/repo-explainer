"""Shared data structures and file-discovery helpers for the static analyzers."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

# Directories that never contain first-party source worth graphing.
IGNORED_DIRS = {
    ".git", ".hg", ".svn", "node_modules", ".venv", "venv", "env", ".env", "dist", "build", "out",
    ".next", ".nuxt", ".svelte-kit", ".turbo", ".cache", "target", "__pycache__", ".pytest_cache",
    ".mypy_cache", ".ruff_cache", ".tox", ".nox", ".idea", ".vscode", "coverage", "htmlcov",
    "site-packages", "bower_components", "vendor", ".dart_tool", ".gradle", "Pods", "DerivedData",
    ".eggs", ".expo", "storybook-static",
}

LOCKFILES = {
    "package-lock.json", "yarn.lock", "pnpm-lock.yaml", "poetry.lock", "Pipfile.lock", "uv.lock",
    "Cargo.lock", "go.sum", "pubspec.lock", "composer.lock", "Gemfile.lock", "bun.lockb",
}

LANGUAGE_BY_EXT = {
    ".py": "python", ".pyi": "python",
    ".js": "javascript", ".jsx": "javascript", ".mjs": "javascript", ".cjs": "javascript",
    ".ts": "typescript", ".tsx": "typescript", ".mts": "typescript", ".cts": "typescript",
    ".go": "go", ".rs": "rust", ".dart": "dart", ".kt": "kotlin", ".kts": "kotlin", ".java": "java",
}

# Broader map used by /api/file for syntax highlighting of arbitrary files.
DISPLAY_LANGUAGE_BY_EXT = {
    **LANGUAGE_BY_EXT,
    ".md": "markdown", ".mdx": "markdown", ".rst": "restructuredtext", ".txt": "text",
    ".json": "json", ".toml": "toml", ".yaml": "yaml", ".yml": "yaml", ".ini": "ini", ".cfg": "ini",
    ".html": "html", ".css": "css", ".scss": "scss", ".sh": "shell", ".bash": "shell", ".ps1": "powershell",
    ".sql": "sql", ".xml": "xml", ".vue": "vue", ".svelte": "svelte", ".c": "c", ".h": "c",
    ".cpp": "cpp", ".hpp": "cpp", ".cs": "csharp", ".rb": "ruby", ".php": "php", ".swift": "swift",
}

MAX_SOURCE_BYTES = 1_000_000  # skip giant generated files

_TEST_FILE_PATTERNS = [
    re.compile(r"^test_.*\.py$"),
    re.compile(r"^.*_test\.py$"),
    re.compile(r"^conftest\.py$"),
    re.compile(r"^.*\.(test|spec)\.[cm]?[jt]sx?$"),
    re.compile(r"^.*_test\.go$"),
    re.compile(r"^.*_test\.dart$"),
    re.compile(r"^.*Tests?\.(java|kt)$"),
]
_TEST_DIRS = {"tests", "test", "__tests__", "testing", "spec", "specs", "__mocks__", "e2e", "androidTest"}


@dataclass
class SymbolInfo:
    name: str
    kind: str  # class | function | interface | variable
    line: int


@dataclass
class ImportRef:
    """An import that was resolved to another file inside the repository."""

    target: str
    symbols: list[str] = field(default_factory=list)


@dataclass
class FileAnalysis:
    path: str  # POSIX, relative to the repo root
    language: str
    lines: int
    size_bytes: int
    symbols: list[SymbolInfo] = field(default_factory=list)
    imports: list[ImportRef] = field(default_factory=list)
    external_imports: list[str] = field(default_factory=list)
    summary_hint: str | None = None
    has_main_guard: bool = False


def to_posix(path: str | Path) -> str:
    s = str(path).replace("\\", "/")
    s = PurePosixPath(s).as_posix() if s else ""
    return "" if s == "." else s


def language_for(path: str) -> str | None:
    lower = path.lower()
    if lower.endswith(".d.ts"):
        return None
    return LANGUAGE_BY_EXT.get(PurePosixPath(lower).suffix)


def display_language_for(path: str) -> str:
    name = PurePosixPath(path).name
    if name == "Dockerfile":
        return "dockerfile"
    if name == "Makefile":
        return "makefile"
    return DISPLAY_LANGUAGE_BY_EXT.get(PurePosixPath(path.lower()).suffix, "text")


def is_test_path(path: str) -> bool:
    p = PurePosixPath(path)
    if any(part in _TEST_DIRS for part in p.parts[:-1]):
        return True
    return any(pattern.match(p.name) for pattern in _TEST_FILE_PATTERNS)


def _is_ignored_file(name: str) -> bool:
    lower = name.lower()
    return (
        name in LOCKFILES
        or lower.endswith((".min.js", ".min.mjs", ".bundle.js", ".map", ".d.ts", ".d.mts", ".d.cts"))
        or lower.endswith(("_pb2.py", "_pb2_grpc.py", ".pb.go", ".g.dart", ".freezed.dart"))
    )


def discover_source_files(root: Path, include_tests: bool = True) -> list[str]:
    """Return POSIX relative paths of analyzable source files under ``root``."""
    found: list[str] = []
    root = root.resolve()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(
            d for d in dirnames
            if d not in IGNORED_DIRS and not d.startswith(".") and not d.endswith(".egg-info")
        )
        rel_dir = Path(dirpath).relative_to(root)
        for name in sorted(filenames):
            if _is_ignored_file(name) or language_for(name) is None:
                continue
            full = Path(dirpath) / name
            if full.is_symlink():
                continue
            try:
                if full.stat().st_size > MAX_SOURCE_BYTES:
                    continue
            except OSError:
                continue
            rel = (rel_dir / name).as_posix()
            if not include_tests and is_test_path(rel):
                continue
            found.append(rel)
    return found


def prioritize(paths: list[str], limit: int) -> list[str]:
    """Pick at most ``limit`` files, preferring non-test, shallow source files."""
    if len(paths) <= limit:
        return paths

    def score(p: str) -> tuple:
        parts = PurePosixPath(p).parts
        docsish = any(x in {"docs", "doc", "examples", "example", "docs_src", "samples", "benchmarks"} for x in parts)
        return (is_test_path(p), docsish, len(parts), p)

    keep = set(sorted(paths, key=score)[:limit])
    return [p for p in paths if p in keep]


def read_text(path: Path) -> str:
    data = path.read_bytes()
    return data.decode("utf-8", errors="replace")


def count_lines(text: str) -> int:
    if not text:
        return 0
    return text.count("\n") + (0 if text.endswith("\n") else 1)


def first_sentence(text: str | None, limit: int = 200) -> str | None:
    if not text:
        return None
    for line in text.strip().splitlines():
        line = line.strip()
        if line:
            return line[:limit]
    return None


_COMMENT_SKIP = re.compile(r"^(eslint|prettier|@ts-|@flow|tslint|jshint|global |copyright|\(c\)|spdx|license|#!|use strict|@license|@jsx|-\*-)", re.I)


_LICENSE_TEXT = re.compile(r"(governed by|licen[cs]ed? under|all rights reserved|license that can be found|apache license|mit license|copyright)", re.I)


def clean_comment_hint(raw: str) -> str | None:
    """Turn a raw block/line comment into a one-line hint."""
    for line in raw.splitlines():
        line = line.strip()
        line = re.sub(r"^(/\*\*?|\*/|\*|///?|//!|#)", "", line).strip()
        line = re.sub(r"\*/$", "", line).strip()
        if not line or _COMMENT_SKIP.match(line) or _LICENSE_TEXT.search(line) or set(line) <= set("-=*/#_ "):
            continue
        return line[:200]
    return None
