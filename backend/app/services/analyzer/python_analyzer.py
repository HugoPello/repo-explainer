"""Python import/symbol extraction using the stdlib ``ast`` module."""

from __future__ import annotations

import ast
import sys
import warnings
from collections import defaultdict
from pathlib import Path, PurePosixPath

from .common import FileAnalysis, ImportRef, SymbolInfo, clean_comment_hint, count_lines, first_sentence, read_text

_STDLIB = set(sys.stdlib_module_names) | {"__future__", "_typeshed", "__main__"}
_PY_SUFFIXES = (".py", ".pyi")


class PythonModuleIndex:
    """Maps dotted module names to repository files.

    Two views are kept:
    * ``qualified``: names derived from the ``__init__.py`` package structure, so
      ``src/pkg/core.py`` (with ``src/pkg/__init__.py``) is ``pkg.core``. This covers
      flat layouts, ``src/`` layouts and nested project folders.
    * ``by_path_suffix``: every >=2-segment suffix of the full path, which covers
      implicit namespace packages (folders without ``__init__.py``).
    """

    def __init__(self, files: list[str]):
        self.files = {f for f in files if f.endswith(_PY_SUFFIXES)}
        self.package_dirs = {str(PurePosixPath(f).parent) for f in self.files if PurePosixPath(f).name in ("__init__.py", "__init__.pyi")}
        self.qualified: dict[str, list[str]] = defaultdict(list)
        self.by_path_suffix: dict[str, list[str]] = defaultdict(list)
        self.local_top_levels: set[str] = set()
        # Top-level names backed by a real package (``__init__.py``); only these may shadow stdlib names.
        self.package_tops: set[str] = set()
        for f in sorted(self.files):
            qname = self._qualified_name(f)
            if qname:
                self.qualified[qname].append(f)
                top = qname.split(".")[0]
                self.local_top_levels.add(top)
                if "." in qname or PurePosixPath(f).stem == "__init__":
                    self.package_tops.add(top)
            parts = self._module_parts(f)
            for i in range(len(parts)):
                if i == 0 or len(parts) - i >= 2:
                    self.by_path_suffix[".".join(parts[i:])].append(f)

    @staticmethod
    def _module_parts(path: str) -> list[str]:
        p = PurePosixPath(path)
        parts = list(p.parent.parts) if str(p.parent) != "." else []
        if p.stem != "__init__":
            parts.append(p.stem)
        return parts

    def _qualified_name(self, path: str) -> str:
        p = PurePosixPath(path)
        names = [] if p.stem == "__init__" else [p.stem]
        d = p.parent
        while str(d) != "." and str(d) in self.package_dirs:
            names.insert(0, d.name)
            d = d.parent
        return ".".join(names)

    @staticmethod
    def _pick(candidates: list[str], importer: str) -> str | None:
        if not candidates:
            return None
        if len(candidates) == 1:
            return candidates[0]
        top = PurePosixPath(importer).parts[0] if importer else ""
        return sorted(candidates, key=lambda c: (PurePosixPath(c).parts[0] != top, len(c), c))[0]

    def resolve_module(self, name: str, importer: str) -> str | None:
        if not name:
            return None
        top = name.split(".")[0]
        if top in _STDLIB and top not in self.package_tops:
            return None
        if name in self.qualified:
            return self._pick(self.qualified[name], importer)
        if "." in name and self.by_path_suffix.get(name):
            return self._pick(self.by_path_suffix[name], importer)
        return None

    def resolve_path(self, base: PurePosixPath) -> str | None:
        """Resolve a filesystem-like module path (used for relative imports)."""
        b = base.as_posix()
        b = "" if b == "." else b
        for candidate in (f"{b}.py", f"{b}.pyi", f"{b}/__init__.py", f"{b}/__init__.pyi"):
            candidate = candidate.lstrip("/")
            if candidate in self.files:
                return candidate
        return None


class _Collector:
    def __init__(self, path: str, index: PythonModuleIndex):
        self.path = path
        self.index = index
        self.edges: dict[str, list[str]] = {}
        self.external: set[str] = set()

    def add(self, target: str | None, symbol: str | None = None) -> None:
        if not target or target == self.path:
            return
        symbols = self.edges.setdefault(target, [])
        if symbol and symbol not in symbols:
            symbols.append(symbol)

    def add_external(self, module: str) -> None:
        top = module.split(".")[0]
        if top and top not in _STDLIB and top not in self.index.local_top_levels and not top.startswith("_"):
            self.external.add(top)

    # -- import forms --------------------------------------------------------
    def visit_import(self, node: ast.Import) -> None:
        for alias in node.names:
            parts = alias.name.split(".")
            for i in range(len(parts), 0, -1):
                target = self.index.resolve_module(".".join(parts[:i]), self.path)
                if target:
                    self.add(target, parts[-1] if i < len(parts) else None)
                    break
            else:
                self.add_external(alias.name)

    def visit_import_from(self, node: ast.ImportFrom) -> None:
        names = [a.name for a in node.names]
        if node.level:
            base = PurePosixPath(self.path).parent
            for _ in range(node.level - 1):
                base = base.parent
            mod_base = base.joinpath(*node.module.split(".")) if node.module else base
            for name in names:
                sub = self.index.resolve_path(mod_base / name) if name != "*" else None
                if sub:
                    self.add(sub, name)
                    continue
                self.add(self.index.resolve_path(mod_base), name)
            return
        module = node.module or ""
        resolved_any = False
        for name in names:
            sub = self.index.resolve_module(f"{module}.{name}", self.path) if name != "*" else None
            if sub:
                self.add(sub, name)
                resolved_any = True
                continue
            parts = module.split(".")
            for i in range(len(parts), 0, -1):
                target = self.index.resolve_module(".".join(parts[:i]), self.path)
                if target:
                    self.add(target, name)
                    resolved_any = True
                    break
        if not resolved_any:
            self.add_external(module)


def _leading_comment(source: str) -> str | None:
    block: list[str] = []
    for line in source.splitlines():
        s = line.strip()
        if s.startswith("#"):
            if s.startswith("#!") or "coding" in s[:25]:
                continue
            block.append(s)
        elif not s:
            if block:
                break
        else:
            break
    return clean_comment_hint("\n".join(block)) if block else None


def _symbols(tree: ast.Module) -> tuple[list[SymbolInfo], bool]:
    symbols: list[SymbolInfo] = []
    main_guard = False
    for node in tree.body:
        if isinstance(node, ast.ClassDef):
            symbols.append(SymbolInfo(node.name, "class", node.lineno))
        elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            symbols.append(SymbolInfo(node.name, "function", node.lineno))
        elif isinstance(node, ast.Assign):
            for t in node.targets:
                if isinstance(t, ast.Name) and not t.id.startswith("_") and t.id != "logger":
                    symbols.append(SymbolInfo(t.id, "variable", node.lineno))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and not node.target.id.startswith("_"):
            symbols.append(SymbolInfo(node.target.id, "variable", node.lineno))
        elif isinstance(node, ast.If):
            test = node.test
            if (
                isinstance(test, ast.Compare)
                and isinstance(test.left, ast.Name)
                and test.left.id == "__name__"
                and any(isinstance(c, ast.Constant) and c.value == "__main__" for c in test.comparators)
            ):
                main_guard = True
    return symbols, main_guard


def analyze_python_file(root: Path, path: str, index: PythonModuleIndex) -> FileAnalysis:
    full = root / path
    source = read_text(full)
    result = FileAnalysis(
        path=path,
        language="python",
        lines=count_lines(source),
        size_bytes=full.stat().st_size,
    )
    try:
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            tree = ast.parse(source, filename=path)
    except (SyntaxError, ValueError):
        result.summary_hint = _leading_comment(source)
        return result

    result.symbols, result.has_main_guard = _symbols(tree)
    result.summary_hint = first_sentence(ast.get_docstring(tree)) or _leading_comment(source)

    collector = _Collector(path, index)
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            collector.visit_import(node)
        elif isinstance(node, ast.ImportFrom):
            collector.visit_import_from(node)
    result.imports = [ImportRef(target=t, symbols=s) for t, s in collector.edges.items()]
    result.external_imports = sorted(collector.external)
    return result
