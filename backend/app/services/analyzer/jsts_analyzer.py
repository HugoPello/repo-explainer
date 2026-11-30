"""JavaScript / TypeScript analysis built on tree-sitter."""

from __future__ import annotations

import json
import posixpath
import re
import threading
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

import tree_sitter_javascript
import tree_sitter_typescript
from tree_sitter import Language, Node, Parser

from .common import FileAnalysis, ImportRef, SymbolInfo, clean_comment_hint, count_lines, read_text

JS_TS_SUFFIXES = (".js", ".jsx", ".mjs", ".cjs", ".ts", ".tsx", ".mts", ".cts")
_RESOLVE_EXTS = (".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".mts", ".cts")
_JS_TO_TS = {".js": (".ts", ".tsx"), ".jsx": (".tsx",), ".mjs": (".mts",), ".cjs": (".cts",)}

_NODE_BUILTINS = {
    "assert", "async_hooks", "buffer", "child_process", "cluster", "console", "constants", "crypto",
    "dgram", "diagnostics_channel", "dns", "domain", "events", "fs", "http", "http2", "https", "inspector",
    "module", "net", "os", "path", "perf_hooks", "process", "punycode", "querystring", "readline", "repl",
    "stream", "string_decoder", "sys", "timers", "tls", "trace_events", "tty", "url", "util", "v8", "vm",
    "wasi", "worker_threads", "zlib", "test",
}

_LANGUAGES: dict[str, Language] = {}
_local = threading.local()


def _language(kind: str) -> Language:
    if kind not in _LANGUAGES:
        if kind == "tsx":
            _LANGUAGES[kind] = Language(tree_sitter_typescript.language_tsx())
        elif kind == "typescript":
            _LANGUAGES[kind] = Language(tree_sitter_typescript.language_typescript())
        else:
            _LANGUAGES[kind] = Language(tree_sitter_javascript.language())
    return _LANGUAGES[kind]


def _parser_for(path: str) -> Parser:
    suffix = PurePosixPath(path).suffix.lower()
    kind = "tsx" if suffix == ".tsx" else "typescript" if suffix in (".ts", ".mts", ".cts") else "javascript"
    parsers = getattr(_local, "parsers", None)
    if parsers is None:
        parsers = _local.parsers = {}
    if kind not in parsers:
        parsers[kind] = Parser(_language(kind))
    return parsers[kind]


# --------------------------------------------------------------------------- tsconfig
_JSONC_TOKENS = re.compile(r'("(?:\\.|[^"\\])*")|//[^\n]*|/\*.*?\*/', re.S)
_TRAILING_COMMA = re.compile(r",(\s*[}\]])")


def parse_jsonc(text: str) -> dict:
    stripped = _JSONC_TOKENS.sub(lambda m: m.group(1) or "", text)
    stripped = _TRAILING_COMMA.sub(r"\1", stripped)
    try:
        data = json.loads(stripped)
    except ValueError:
        return {}
    return data if isinstance(data, dict) else {}


@dataclass
class TsConfig:
    directory: str  # POSIX dir of the config, "" for repo root
    base_url: str | None = None  # POSIX dir, relative to repo root
    paths: list[tuple[str, list[str]]] = field(default_factory=list)
    paths_base: str = ""


def _norm(p: str) -> str | None:
    n = posixpath.normpath(p) if p else "."
    if n == ".":
        return ""
    if n.startswith("../") or n == ".." or n.startswith("/"):
        return None
    return n


def _load_tsconfig(root: Path, rel_path: str, depth: int = 0) -> tuple[dict, dict[str, str]]:
    """Return merged compilerOptions plus the directory each relevant option came from."""
    try:
        raw = parse_jsonc(read_text(root / rel_path))
    except OSError:
        return {}, {}
    cfg_dir = posixpath.dirname(rel_path)
    options: dict = {}
    origins: dict[str, str] = {}
    extends = raw.get("extends")
    if depth < 5 and extends:
        for ext in extends if isinstance(extends, list) else [extends]:
            if isinstance(ext, str) and ext.startswith("."):
                target = _norm(posixpath.join(cfg_dir, ext))
                if target is None:
                    continue
                if not target.endswith(".json"):
                    target += ".json"
                parent_opts, parent_origins = _load_tsconfig(root, target, depth + 1)
                options.update(parent_opts)
                origins.update(parent_origins)
    own = raw.get("compilerOptions") or {}
    if isinstance(own, dict):
        for key in ("baseUrl", "paths"):
            if key in own:
                options[key] = own[key]
                origins[key] = cfg_dir
    return options, origins


class JsModuleResolver:
    def __init__(self, root: Path, files: list[str], config_files: list[str]):
        self.root = root
        self.files = set(files)
        self.configs: dict[str, TsConfig] = {}
        # tsconfig.json wins over jsconfig.json in the same directory.
        for cfg in sorted(config_files, key=lambda c: (PurePosixPath(c).name != "tsconfig.json", c)):
            directory = posixpath.dirname(cfg)
            if directory in self.configs:
                continue
            options, origins = _load_tsconfig(root, cfg)
            tc = TsConfig(directory=directory)
            base_url = options.get("baseUrl")
            if isinstance(base_url, str):
                tc.base_url = _norm(posixpath.join(origins.get("baseUrl", directory), base_url))
            paths = options.get("paths")
            if isinstance(paths, dict):
                tc.paths = [(k, [t for t in v if isinstance(t, str)]) for k, v in paths.items() if isinstance(v, list)]
                # Longest prefix first, like TypeScript.
                tc.paths.sort(key=lambda kv: -len(kv[0].split("*")[0]))
                tc.paths_base = tc.base_url if tc.base_url is not None else origins.get("paths", directory)
            self.configs[directory] = tc

    def _config_for(self, importer: str) -> TsConfig | None:
        d = posixpath.dirname(importer)
        while True:
            if d in self.configs:
                return self.configs[d]
            if not d:
                return None
            d = posixpath.dirname(d)

    def _try_file(self, base: str | None) -> str | None:
        if base is None:
            return None
        candidates = [base]
        stem, ext = posixpath.splitext(base)
        if ext in _JS_TO_TS:
            candidates += [stem + alt for alt in _JS_TO_TS[ext]]
        candidates += [base + e for e in _RESOLVE_EXTS]
        candidates += [posixpath.join(base, "index" + e) if base else "index" + e for e in _RESOLVE_EXTS]
        for c in candidates:
            if c in self.files:
                return c
        return None

    def resolve(self, spec: str, importer: str) -> str | None:
        spec = spec.split("?")[0].split("#")[0] if not spec.startswith("#") else spec
        if not spec:
            return None
        if spec.startswith(("./", "../")) or spec in (".", ".."):
            return self._try_file(_norm(posixpath.join(posixpath.dirname(importer), spec)))
        cfg = self._config_for(importer)
        if cfg is None:
            return None
        for pattern, targets in cfg.paths:
            if "*" in pattern:
                prefix, _, suffix = pattern.partition("*")
                if not (spec.startswith(prefix) and spec.endswith(suffix) and len(spec) >= len(prefix) + len(suffix)):
                    continue
                star = spec[len(prefix): len(spec) - len(suffix) if suffix else None]
            elif spec != pattern:
                continue
            else:
                star = ""
            for target in targets:
                hit = self._try_file(_norm(posixpath.join(cfg.paths_base, target.replace("*", star))))
                if hit:
                    return hit
        if cfg.base_url is not None:
            return self._try_file(_norm(posixpath.join(cfg.base_url, spec)))
        return None


def external_package_name(spec: str) -> str | None:
    if not spec or spec.startswith(("node:", "bun:", "virtual:", "data:", "http:", "https:")):
        return None
    if not re.match(r"^[@a-zA-Z0-9]", spec) or spec.startswith("@/"):
        return None
    parts = spec.split("/")
    name = "/".join(parts[:2]) if spec.startswith("@") and len(parts) >= 2 else parts[0]
    if name in _NODE_BUILTINS:
        return None
    return name


# --------------------------------------------------------------------------- tree walking
def _text(node: Node | None) -> str:
    return node.text.decode("utf-8", errors="replace") if node is not None and node.text is not None else ""


def _string_value(node: Node | None) -> str | None:
    if node is None:
        return None
    if node.type == "string":
        return "".join(_text(c) for c in node.children if c.type == "string_fragment")
    if node.type == "template_string" and not any(c.type == "template_substitution" for c in node.children):
        return _text(node)[1:-1]
    return None


def _import_clause_symbols(clause: Node) -> list[str]:
    names: list[str] = []
    for child in clause.children:
        if child.type == "identifier":
            names.append(_text(child))
        elif child.type == "namespace_import":
            names.append("*")
        elif child.type == "named_imports":
            for spec in child.children:
                if spec.type == "import_specifier":
                    name = spec.child_by_field_name("name")
                    if name is not None:
                        names.append(_text(name))
    return names


def _export_clause_symbols(stmt: Node) -> list[str]:
    names: list[str] = []
    for child in stmt.children:
        if child.type == "*" or child.type == "namespace_export":
            names.append("*")
        elif child.type == "export_clause":
            for spec in child.children:
                if spec.type == "export_specifier":
                    name = spec.child_by_field_name("name")
                    if name is not None:
                        names.append(_text(name))
    return names


_FUNC_VALUES = {"arrow_function", "function_expression", "function", "generator_function"}
_DECL_KINDS = {
    "function_declaration": "function",
    "generator_function_declaration": "function",
    "function_signature": "function",
    "class_declaration": "class",
    "abstract_class_declaration": "class",
    "class": "class",
    "interface_declaration": "interface",
    "type_alias_declaration": "interface",
    "enum_declaration": "class",
}


def _declaration_symbols(decl: Node, exported: bool) -> list[SymbolInfo]:
    out: list[SymbolInfo] = []
    kind = _DECL_KINDS.get(decl.type)
    if kind:
        name = decl.child_by_field_name("name")
        if name is not None:
            out.append(SymbolInfo(_text(name), kind, decl.start_point[0] + 1))
    elif decl.type in ("lexical_declaration", "variable_declaration"):
        for d in decl.children:
            if d.type != "variable_declarator":
                continue
            name = d.child_by_field_name("name")
            value = d.child_by_field_name("value")
            is_func = value is not None and value.type in _FUNC_VALUES
            if name is not None and name.type == "identifier" and (exported or is_func):
                out.append(SymbolInfo(_text(name), "function" if is_func else "variable", d.start_point[0] + 1))
    return out


def _collect_symbols(root: Node) -> list[SymbolInfo]:
    symbols: list[SymbolInfo] = []
    for child in root.children:
        if child.type == "export_statement":
            decl = child.child_by_field_name("declaration")
            if decl is not None:
                symbols += _declaration_symbols(decl, exported=True)
                continue
            value = child.child_by_field_name("value")
            if value is not None and value.type in _DECL_KINDS:
                symbols += _declaration_symbols(value, exported=True)
            elif value is not None and value.type in _FUNC_VALUES | {"class"}:
                symbols.append(SymbolInfo("default", "class" if value.type == "class" else "function", child.start_point[0] + 1))
        else:
            symbols += _declaration_symbols(child, exported=False)
    seen: set[str] = set()
    unique = []
    for s in symbols:
        if s.name not in seen:
            seen.add(s.name)
            unique.append(s)
    return unique[:80]


def _leading_comment(root: Node) -> str | None:
    texts: list[str] = []
    for child in root.children:
        if child.type == "comment":
            texts.append(_text(child))
            continue
        if child.type in ("hash_bang_line",):
            continue
        if child.type == "expression_statement" and _string_value(child.child(0)) in ("use strict", "use client", "use server"):
            continue
        break
    for t in texts:
        hint = clean_comment_hint(t)
        if hint:
            return hint
    return None


def _module_specifiers(root: Node) -> list[tuple[str, list[str]]]:
    found: list[tuple[str, list[str]]] = []
    stack = [root]
    while stack:
        node = stack.pop()
        t = node.type
        if t == "import_statement":
            source = _string_value(node.child_by_field_name("source"))
            symbols: list[str] = []
            for child in node.children:
                if child.type == "import_clause":
                    symbols = _import_clause_symbols(child)
                elif child.type == "import_require_clause" and source is None:
                    source = _string_value(child.child_by_field_name("source"))
                    ident = child.child(0)
                    symbols = [_text(ident)] if ident is not None and ident.type == "identifier" else []
            if source is not None:
                found.append((source, symbols))
            continue
        if t == "export_statement":
            source = _string_value(node.child_by_field_name("source"))
            if source is not None:
                found.append((source, _export_clause_symbols(node)))
                continue
        if t == "call_expression":
            fn = node.child_by_field_name("function")
            if fn is not None and (fn.type == "import" or (fn.type == "identifier" and _text(fn) == "require")):
                args = node.child_by_field_name("arguments")
                first = next((c for c in args.children if c.is_named), None) if args is not None else None
                spec = _string_value(first)
                if spec is not None:
                    found.append((spec, []))
        stack.extend(reversed(node.children))
    return found


def analyze_jsts_file(root: Path, path: str, resolver: JsModuleResolver) -> FileAnalysis:
    full = root / path
    raw = full.read_bytes()
    source = raw.decode("utf-8", errors="replace")
    language = "typescript" if PurePosixPath(path).suffix.lower() in (".ts", ".tsx", ".mts", ".cts") else "javascript"
    result = FileAnalysis(path=path, language=language, lines=count_lines(source), size_bytes=len(raw))
    tree = _parser_for(path).parse(raw)
    root_node = tree.root_node
    result.symbols = _collect_symbols(root_node)
    result.summary_hint = _leading_comment(root_node)

    edges: dict[str, list[str]] = {}
    external: set[str] = set()
    for spec, symbols in _module_specifiers(root_node):
        target = resolver.resolve(spec, path)
        if target:
            if target == path:
                continue
            bucket = edges.setdefault(target, [])
            for s in symbols:
                if s not in bucket:
                    bucket.append(s)
        elif not spec.startswith("."):
            pkg = external_package_name(spec)
            if pkg:
                external.add(pkg)
    result.imports = [ImportRef(t, s) for t, s in edges.items()]
    result.external_imports = sorted(external)
    return result
