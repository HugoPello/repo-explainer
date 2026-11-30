"""Turns per-file analyses into the graph returned by ``/api/analyze``."""

from __future__ import annotations

import json
import re
import tomllib
from collections import Counter
from pathlib import Path, PurePosixPath

from app.schemas import GraphEdge, GraphNode, RepoStats, Symbol

from .common import FileAnalysis, is_test_path, read_text

_DOCS_DIRS = {"docs", "doc", "documentation", "examples", "example", "docs_src", "samples", "sample", "demo", "demos", "tutorial", "tutorials", "benchmarks", "benchmark"}
_CONFIG_NAMES = {
    "setup.py", "conftest.py", "noxfile.py", "tasks.py", "fabfile.py", "gulpfile.js", "gruntfile.js",
    "webpack.config.js", "babel.config.js", "build.gradle.kts", "settings.gradle.kts", "build.rs",
}
_CONFIG_STEMS = {"config", "configs", "settings", "conf", "configuration", "env", "_config", "_settings", "setup", "environment"}
_CONFIG_DIRS = {"config", "configs", "settings", "conf", ".config"}
_ENTRY_STEMS = {"__main__", "main", "cli", "app", "server", "manage", "wsgi", "asgi", "run", "index", "lib", "application", "entry", "bootstrap"}
_ENTRY_DIRS = {"bin", "cmd", "scripts"}
_API_DIRS = {"api", "apis", "routes", "routers", "router", "endpoints", "controllers", "controller", "handlers", "graphql", "rest", "rpc", "resolvers", "middleware", "middlewares"}
_API_STEM = re.compile(r"(^|[_\-.])(routes?|routers?|controllers?|handlers?|endpoints?|api|views|resolvers?|middleware)$")
_UI_DIRS = {"components", "component", "pages", "screens", "ui", "widgets", "layouts", "templates", "views", "hooks", "styles", "app"}
_MODEL_DIRS = {"models", "model", "schemas", "schema", "entities", "entity", "types", "dto", "dtos", "domain", "interfaces", "typings"}
_MODEL_STEM = re.compile(r"(^|[_\-.])(models?|schemas?|types|entity|entities|dtos?|typing|typings|interfaces)$")
_UTIL_DIRS = {"utils", "util", "helpers", "helper", "common", "shared", "tools", "misc", "_internal", "internal"}
_UTIL_STEM = re.compile(r"(^|[_\-.])(utils?|helpers?|_?compat|common|misc|tools|toolkit|functional|decorators?)$")
_CORE_STEMS = {"core", "_core", "base", "engine", "kernel", "client", "session", "runtime", "store"}


def _percentile(values: list[int], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = min(len(ordered) - 1, max(0, int(round(pct * (len(ordered) - 1)))))
    return float(ordered[idx])


def classify_role(path: str, analysis: FileAnalysis, in_degree: int, core_threshold: float) -> str:
    p = PurePosixPath(path)
    name = p.name.lower()
    stem = name.rsplit(".", 1)[0]
    suffix = p.suffix.lower()
    dirs = {d.lower() for d in p.parts[:-1]}
    is_js = suffix in (".js", ".jsx", ".ts", ".tsx", ".mjs", ".cjs", ".mts", ".cts")

    if is_test_path(path):
        return "test"
    if dirs & _DOCS_DIRS:
        return "docs"
    if (
        name in _CONFIG_NAMES
        or re.match(r"^[\w.-]+\.config\.[cm]?[jt]s$", name)
        or stem in _CONFIG_STEMS
        or dirs & _CONFIG_DIRS
    ):
        return "config"
    depth = len(p.parts) - 1
    if (
        stem == "__main__"
        or (stem in _ENTRY_STEMS and not (stem == "app" and suffix in (".tsx", ".jsx")) and (stem != "index" or depth <= 1) and (stem != "lib" or suffix == ".rs"))
        or (dirs & _ENTRY_DIRS and depth <= 3)
        or (analysis.has_main_guard and in_degree == 0)
    ):
        return "entrypoint"
    if dirs & _API_DIRS or _API_STEM.search(stem):
        if not (is_js and suffix in (".tsx", ".jsx")):
            return "api"
    if dirs & _MODEL_DIRS or _MODEL_STEM.search(stem):
        return "model"
    if suffix in (".tsx", ".jsx") or (is_js and dirs & _UI_DIRS) or suffix == ".dart" and dirs & {"widgets", "screens", "pages", "views", "ui"}:
        return "ui"
    if dirs & _UTIL_DIRS or _UTIL_STEM.search(stem):
        return "util"
    if stem in _CORE_STEMS or (in_degree > 0 and in_degree >= core_threshold):
        return "core"
    return "module"


# --------------------------------------------------------------------------- dependencies
_DEP_NAME = re.compile(r"^\s*([A-Za-z0-9@][A-Za-z0-9._/@-]*)")
_MANIFEST_NAMES = {"pyproject.toml", "package.json", "go.mod", "Cargo.toml", "pubspec.yaml", "setup.cfg"}


def _is_manifest(name: str) -> bool:
    return name in _MANIFEST_NAMES or bool(re.match(r"^requirements([-_.][\w.-]+)?\.(txt|in)$", name))


def _dep_name(spec: str) -> str | None:
    m = _DEP_NAME.match(spec)
    if not m:
        return None
    name = m.group(1)
    if "/" in name and not name.startswith("@"):
        return None  # URLs / paths
    return name.rstrip(".")


def parse_manifest(root: Path, rel_path: str) -> tuple[list[str], str | None]:
    """Return (dependency names, description) for a manifest file."""
    name = PurePosixPath(rel_path).name
    try:
        text = read_text(root / rel_path)
    except OSError:
        return [], None
    deps: list[str] = []
    description: str | None = None
    try:
        if name == "pyproject.toml":
            data = tomllib.loads(text)
            project = data.get("project") or {}
            description = project.get("description") if isinstance(project.get("description"), str) else None
            deps += [d for d in (_dep_name(x) for x in project.get("dependencies") or [] if isinstance(x, str)) if d]
            poetry = ((data.get("tool") or {}).get("poetry") or {})
            description = description or (poetry.get("description") if isinstance(poetry.get("description"), str) else None)
            deps += [k for k in (poetry.get("dependencies") or {}) if k.lower() != "python"]
        elif name.startswith("requirements"):
            for line in text.splitlines():
                line = line.split("#")[0].strip()
                if not line or line.startswith("-"):
                    continue
                d = _dep_name(line)
                if d:
                    deps.append(d)
        elif name == "setup.cfg":
            m = re.search(r"install_requires\s*=\s*\n((?:[ \t]+.+\n?)+)", text)
            if m:
                deps += [d for d in (_dep_name(x) for x in m.group(1).splitlines()) if d]
        elif name == "package.json":
            data = json.loads(text)
            if isinstance(data, dict):
                description = data.get("description") if isinstance(data.get("description"), str) else None
                for key in ("dependencies", "peerDependencies"):
                    section = data.get(key)
                    if isinstance(section, dict):
                        deps += list(section)
        elif name == "go.mod":
            for m in re.finditer(r"^\s*(?:require\s+)?([\w.\-]+\.[\w.\-/]+)\s+v[\w.\-+]+", text, re.M):
                deps.append(m.group(1))
        elif name == "Cargo.toml":
            data = tomllib.loads(text)
            description = (data.get("package") or {}).get("description")
            for key in ("dependencies", "workspace"):
                section = data.get(key) or {}
                if key == "workspace":
                    section = section.get("dependencies") or {}
                if isinstance(section, dict):
                    deps += list(section)
        elif name == "pubspec.yaml":
            m = re.search(r"^description:\s*['\"]?(.+?)['\"]?\s*$", text, re.M)
            description = m.group(1) if m else None
            block = re.search(r"^dependencies:\s*\n((?:[ \t]+.*\n?|\s*\n)+)", text, re.M)
            if block:
                for line in block.group(1).splitlines():
                    km = re.match(r"^  ([A-Za-z_][\w-]*)\s*:", line)
                    if km:
                        deps.append(km.group(1))
    except (ValueError, tomllib.TOMLDecodeError, AttributeError, TypeError):
        pass
    return deps, (description.strip() or None) if isinstance(description, str) else None


def collect_dependencies(root: Path, manifests: list[str]) -> tuple[list[str], str | None]:
    deps: list[str] = []
    description: str | None = None
    for rel in sorted(manifests, key=lambda m: (m.count("/"), m)):
        parts = PurePosixPath(rel).parts
        if len(parts) > 3 or any(p.lower() in _DOCS_DIRS or p.lower() in {"tests", "test", "fixtures"} for p in parts[:-1]):
            continue
        found, desc = parse_manifest(root, rel)
        deps += found
        if description is None and desc and len(parts) == 1:
            description = desc
    seen: set[str] = set()
    unique: list[str] = []
    for d in deps:
        key = d.lower()
        if key not in seen:
            seen.add(key)
            unique.append(d)
    return sorted(unique, key=str.lower)[:150], description


# --------------------------------------------------------------------------- graph
def build_graph(
    analyses: list[FileAnalysis],
    manifest_dependencies: list[str],
) -> tuple[list[GraphNode], list[GraphEdge], RepoStats]:
    known = {a.path for a in analyses}
    edge_symbols: dict[tuple[str, str], list[str]] = {}
    for a in analyses:
        for imp in a.imports:
            target = imp.target.replace("\\", "/")
            if target not in known or target == a.path:
                continue
            bucket = edge_symbols.setdefault((a.path, target), [])
            for s in imp.symbols:
                if s and s not in bucket:
                    bucket.append(s)

    in_deg: Counter[str] = Counter()
    out_deg: Counter[str] = Counter()
    for source, target in edge_symbols:
        out_deg[source] += 1
        in_deg[target] += 1

    positive = [v for v in in_deg.values() if v > 0]
    core_threshold = max(3.0, _percentile(positive, 0.8))

    nodes: list[GraphNode] = []
    for a in sorted(analyses, key=lambda x: x.path):
        p = PurePosixPath(a.path)
        directory = str(p.parent) if str(p.parent) != "." else ""
        nodes.append(
            GraphNode(
                id=a.path,
                label=p.name,
                path=a.path,
                directory=directory,
                language=a.language,
                role=classify_role(a.path, a, in_deg[a.path], core_threshold),  # type: ignore[arg-type]
                lines=a.lines,
                size_bytes=a.size_bytes,
                in_degree=in_deg[a.path],
                out_degree=out_deg[a.path],
                symbols=[Symbol(name=s.name, kind=s.kind, line=s.line) for s in a.symbols],  # type: ignore[arg-type]
                external_imports=sorted(set(a.external_imports)),
                summary_hint=a.summary_hint,
            )
        )

    edges = [
        GraphEdge(id=f"{s}->{t}", source=s, target=t, kind="import", symbols=sorted(syms))
        for (s, t), syms in sorted(edge_symbols.items())
    ]

    external = list(manifest_dependencies)
    if not external:
        usage: Counter[str] = Counter()
        for a in analyses:
            usage.update(set(a.external_imports))
        external = sorted(name for name, _ in usage.most_common(60))

    stats = RepoStats(
        total_files=len(nodes),
        total_edges=len(edges),
        total_lines=sum(n.lines for n in nodes),
        languages=dict(sorted(Counter(n.language for n in nodes).items(), key=lambda kv: (-kv[1], kv[0]))),
        external_dependencies=external,
    )
    return nodes, edges, stats
