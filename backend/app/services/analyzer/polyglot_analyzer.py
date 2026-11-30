"""Lightweight regex-based import/symbol extraction for Go, Rust, Dart, Kotlin and Java."""

from __future__ import annotations

import posixpath
import re
from collections import defaultdict
from pathlib import Path, PurePosixPath

from .common import FileAnalysis, ImportRef, SymbolInfo, clean_comment_hint, count_lines, read_text

POLYGLOT_LANGUAGES = {"go", "rust", "dart", "kotlin", "java"}
_MAX_PACKAGE_FANOUT = 8


def _line_of(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def _strip_block_comments(text: str) -> str:
    # Keep newlines so line numbers stay correct.
    return re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)


def _leading_comment(text: str) -> str | None:
    lines = []
    in_block = False
    for line in text.splitlines():
        s = line.strip()
        if in_block:
            lines.append(s)
            if "*/" in s:
                in_block = False
            continue
        if s.startswith("//"):
            lines.append(s)
        elif s.startswith("/*"):
            lines.append(s)
            in_block = "*/" not in s
        elif not s:
            continue
        else:
            break
    return clean_comment_hint("\n".join(lines)) if lines else None


def _symbols(text: str, patterns: list[tuple[str, re.Pattern[str]]]) -> list[SymbolInfo]:
    out: list[SymbolInfo] = []
    seen: set[str] = set()
    for kind, pattern in patterns:
        for m in pattern.finditer(text):
            name = m.group("name")
            if name and name not in seen:
                seen.add(name)
                out.append(SymbolInfo(name, kind, _line_of(text, m.start("name"))))
    out.sort(key=lambda s: s.line)
    return out[:80]


# --------------------------------------------------------------------------- patterns
_GO_SYMBOLS = [
    ("function", re.compile(r"^func\s+(?:\([^)]*\)\s*)?(?P<name>[A-Za-z_]\w*)", re.M)),
    ("interface", re.compile(r"^type\s+(?P<name>[A-Za-z_]\w*)\s+interface\b", re.M)),
    ("class", re.compile(r"^type\s+(?P<name>[A-Za-z_]\w*)\s+struct\b", re.M)),
    ("variable", re.compile(r"^(?:var|const)\s+(?P<name>[A-Za-z_]\w*)", re.M)),
]
_RUST_SYMBOLS = [
    ("function", re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:async\s+)?(?:const\s+)?(?:unsafe\s+)?fn\s+(?P<name>\w+)", re.M)),
    ("class", re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?(?:struct|enum|union)\s+(?P<name>\w+)", re.M)),
    ("interface", re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?trait\s+(?P<name>\w+)", re.M)),
    ("variable", re.compile(r"^(?:pub(?:\([^)]*\))?\s+)?(?:const|static)\s+(?P<name>[A-Z_]\w*)", re.M)),
]
_DART_SYMBOLS = [
    ("class", re.compile(r"^(?:abstract\s+|sealed\s+|base\s+|final\s+)*(?:class|mixin|enum|extension)\s+(?P<name>\w+)", re.M)),
    ("function", re.compile(r"^(?!return|if|for|while|switch|class|import|export|part|library)[\w<>?,\s\[\]]*?\s(?P<name>[a-z_]\w*)\s*\([^;{]*\)\s*(?:async\s*)?(?:\{|=>)", re.M)),
]
_JVM_SYMBOLS = [
    ("interface", re.compile(r"^\s*(?:public\s+|private\s+|protected\s+|internal\s+|sealed\s+|fun\s+)*(?:@interface|interface)\s+(?P<name>\w+)", re.M)),
    ("class", re.compile(r"^\s*(?:(?:public|private|protected|internal|abstract|final|open|sealed|data|enum|static|inner|value|annotation)\s+)*(?:class|enum|record|object)\s+(?P<name>\w+)", re.M)),
    ("function", re.compile(r"^\s*(?:(?:public|private|protected|internal|override|suspend|inline|open|operator|infix|tailrec)\s+)*fun\s+(?:<[^>]*>\s*)?(?:[\w.]+\.)?(?P<name>\w+)\s*\(", re.M)),
]

_GO_IMPORT_BLOCK = re.compile(r"^import\s*\((?P<body>.*?)^\)", re.M | re.S)
_GO_IMPORT_LINE = re.compile(r'^import\s+(?:[\w.]+\s+)?"(?P<path>[^"]+)"', re.M)
_GO_IMPORT_IN_BLOCK = re.compile(r'(?:[\w.]+\s+)?"(?P<path>[^"]+)"')
_RUST_USE = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?use\s+(?P<path>[^;]+);", re.M)
_RUST_MOD = re.compile(r"^\s*(?:pub(?:\([^)]*\))?\s+)?mod\s+(?P<name>\w+)\s*;", re.M)
_RUST_EXTERN = re.compile(r"^\s*extern\s+crate\s+(?P<name>\w+)", re.M)
_DART_IMPORT = re.compile(r"""^\s*(?:import|export|part)\s+['"](?P<uri>[^'"]+)['"]""", re.M)
_JVM_PACKAGE = re.compile(r"^\s*package\s+(?P<pkg>[\w.]+)", re.M)
_JVM_IMPORT = re.compile(r"^\s*import\s+(?:static\s+)?(?P<name>[\w.]+(?:\.\*)?)(?:\s+as\s+\w+)?\s*;?", re.M)

_RUST_BUILTIN_CRATES = {"std", "core", "alloc", "crate", "self", "super", "proc_macro", "test"}
_JVM_STD_PREFIXES = ("java.", "javax.", "kotlin.", "kotlinx.coroutines.", "jdk.", "sun.")


class PolyglotIndex:
    def __init__(self, root: Path, files: list[str]):
        self.root = root
        self.files = set(files)
        self.by_dir: dict[str, list[str]] = defaultdict(list)
        for f in sorted(files):
            self.by_dir[posixpath.dirname(f)].append(f)

        # Go: module path from go.mod files.
        self.go_modules: list[tuple[str, str]] = []  # (module path, dir)
        # Dart: package name from pubspec.yaml files.
        self.dart_packages: dict[str, str] = {}
        # Rust: crate roots (dir containing Cargo.toml -> src).
        self.rust_crates: list[str] = []
        # JVM: fully qualified class name -> file; package -> files.
        self.jvm_classes: dict[str, str] = {}
        self.jvm_packages: dict[str, list[str]] = defaultdict(list)

        for f in files:
            lang_ext = PurePosixPath(f).suffix
            if lang_ext in (".java", ".kt", ".kts"):
                try:
                    head = read_text(root / f)[:5000]
                except OSError:
                    continue
                m = _JVM_PACKAGE.search(head)
                pkg = m.group("pkg") if m else ""
                fq = f"{pkg}.{PurePosixPath(f).stem}" if pkg else PurePosixPath(f).stem
                self.jvm_classes.setdefault(fq, f)
                self.jvm_packages[pkg].append(f)

    def register_manifest(self, rel_path: str) -> None:
        name = PurePosixPath(rel_path).name
        directory = posixpath.dirname(rel_path)
        try:
            text = read_text(self.root / rel_path)
        except OSError:
            return
        if name == "go.mod":
            m = re.search(r"^module\s+(\S+)", text, re.M)
            if m:
                self.go_modules.append((m.group(1), directory))
        elif name == "pubspec.yaml":
            m = re.search(r"^name:\s*['\"]?([\w-]+)", text, re.M)
            if m:
                self.dart_packages[m.group(1)] = directory
        elif name == "Cargo.toml":
            self.rust_crates.append(directory)

    def package_files(self, directory: str, exclude: str, test_suffix: str | None = None) -> list[str]:
        files = [f for f in self.by_dir.get(directory, []) if f != exclude]
        if test_suffix:
            files = [f for f in files if not f.endswith(test_suffix)]
        return files[:_MAX_PACKAGE_FANOUT]


def _join(*parts: str) -> str | None:
    p = posixpath.normpath(posixpath.join(*parts)) if any(parts) else ""
    if p == ".":
        return ""
    if p.startswith(".."):
        return None
    return p


# --------------------------------------------------------------------------- per language
def _go(text: str, path: str, index: PolyglotIndex, edges: dict[str, list[str]], external: set[str]) -> None:
    imports = [m.group("path") for m in _GO_IMPORT_LINE.finditer(text)]
    for block in _GO_IMPORT_BLOCK.finditer(text):
        imports += [m.group("path") for m in _GO_IMPORT_IN_BLOCK.finditer(block.group("body"))]
    for imp in imports:
        matched = False
        for module, mod_dir in sorted(index.go_modules, key=lambda x: -len(x[0])):
            if imp == module or imp.startswith(module + "/"):
                rel = _join(mod_dir, imp[len(module):].lstrip("/"))
                if rel is not None:
                    for f in index.package_files(rel, path, "_test.go"):
                        edges.setdefault(f, [])
                    matched = True
                break
        if not matched and "." in imp.split("/")[0]:
            external.add("/".join(imp.split("/")[:3]))


def _rust(text: str, path: str, index: PolyglotIndex, edges: dict[str, list[str]], external: set[str]) -> None:
    file_dir = posixpath.dirname(path)
    stem = PurePosixPath(path).stem
    # Directory holding this module's children.
    child_dir = file_dir if stem in ("mod", "lib", "main") else posixpath.join(file_dir, stem)
    crate_src = None
    for crate_dir in sorted(index.rust_crates, key=len, reverse=True):
        src = posixpath.join(crate_dir, "src") if crate_dir else "src"
        if path.startswith(src + "/"):
            crate_src = src
            break

    def find(dir_: str | None, segments: list[str]) -> tuple[str | None, list[str]]:
        if dir_ is None:
            return None, []
        best: str | None = None
        symbols: list[str] = []
        cur = dir_
        for i, seg in enumerate(segments):
            if seg in ("*", "self") or not re.match(r"^\w+$", seg):
                break
            hit = next((c for c in (f"{cur}/{seg}.rs".lstrip("/"), f"{cur}/{seg}/mod.rs".lstrip("/")) if c in index.files), None)
            if hit is None:
                symbols = segments[i:i + 1]
                break
            best, cur = hit, posixpath.join(cur, seg)
        return best, symbols

    for m in _RUST_MOD.finditer(text):
        name = m.group("name")
        for c in (f"{child_dir}/{name}.rs".lstrip("/"), f"{child_dir}/{name}/mod.rs".lstrip("/")):
            if c in index.files:
                edges.setdefault(c, [])
                break
    for m in _RUST_EXTERN.finditer(text):
        if m.group("name") not in _RUST_BUILTIN_CRATES:
            external.add(m.group("name"))
    for m in _RUST_USE.finditer(text):
        use = re.sub(r"\s+", "", m.group("path"))
        head, _, rest = use.partition("::")
        segments = [s for s in re.split(r"::|\{|\}|,", rest) if s][:6] if rest else []
        base: str | None
        if head == "crate":
            base = crate_src
        elif head == "self":
            base = child_dir
        elif head == "super":
            base = file_dir if stem not in ("mod", "lib", "main") else (posixpath.dirname(file_dir) if file_dir else None)
        else:
            if head not in _RUST_BUILTIN_CRATES and re.match(r"^\w+$", head):
                external.add(head)
            continue
        target, symbols = find(base, segments)
        if target and target != path:
            bucket = edges.setdefault(target, [])
            for s in symbols:
                if s not in bucket:
                    bucket.append(s)


def _dart(text: str, path: str, index: PolyglotIndex, edges: dict[str, list[str]], external: set[str]) -> None:
    for m in _DART_IMPORT.finditer(text):
        uri = m.group("uri")
        if uri.startswith("dart:"):
            continue
        if uri.startswith("package:"):
            pkg, _, rest = uri[len("package:"):].partition("/")
            if pkg in index.dart_packages:
                target = _join(index.dart_packages[pkg], "lib", rest)
            else:
                external.add(pkg)
                continue
        else:
            target = _join(posixpath.dirname(path), uri)
        if target and target in index.files and target != path:
            edges.setdefault(target, [])


def _jvm(text: str, path: str, index: PolyglotIndex, edges: dict[str, list[str]], external: set[str]) -> None:
    for m in _JVM_IMPORT.finditer(text):
        name = m.group("name")
        if name.endswith(".*"):
            for f in index.jvm_packages.get(name[:-2], [])[:_MAX_PACKAGE_FANOUT]:
                if f != path:
                    edges.setdefault(f, [])
            if name[:-2] in index.jvm_packages:
                continue
        else:
            parts = name.split(".")
            hit = None
            for i in range(len(parts), 1, -1):  # handles nested classes / static members
                fq = ".".join(parts[:i])
                if fq in index.jvm_classes:
                    hit = index.jvm_classes[fq]
                    symbol = parts[i] if i < len(parts) else parts[i - 1]
                    break
            if hit:
                if hit != path:
                    bucket = edges.setdefault(hit, [])
                    if symbol not in bucket:
                        bucket.append(symbol)
                continue
        if not name.startswith(_JVM_STD_PREFIXES) and name.count(".") >= 2:
            external.add(".".join(name.split(".")[:2]))


def analyze_polyglot_file(root: Path, path: str, language: str, index: PolyglotIndex) -> FileAnalysis:
    full = root / path
    raw_text = read_text(full)
    result = FileAnalysis(path=path, language=language, lines=count_lines(raw_text), size_bytes=full.stat().st_size)
    result.summary_hint = _leading_comment(raw_text)
    text = _strip_block_comments(raw_text)
    edges: dict[str, list[str]] = {}
    external: set[str] = set()
    if language == "go":
        result.symbols = _symbols(text, _GO_SYMBOLS)
        result.has_main_guard = bool(re.search(r"^package\s+main\b", text, re.M)) and bool(re.search(r"^func\s+main\s*\(", text, re.M))
        _go(text, path, index, edges, external)
    elif language == "rust":
        result.symbols = _symbols(text, _RUST_SYMBOLS)
        result.has_main_guard = bool(re.search(r"^fn\s+main\s*\(", text, re.M))
        _rust(text, path, index, edges, external)
    elif language == "dart":
        result.symbols = _symbols(text, _DART_SYMBOLS)
        result.has_main_guard = bool(re.search(r"^\s*(?:Future<void>|void)?\s*main\s*\(", text, re.M))
        _dart(text, path, index, edges, external)
    elif language in ("java", "kotlin"):
        result.symbols = _symbols(text, _JVM_SYMBOLS)
        result.has_main_guard = bool(re.search(r"static\s+void\s+main\s*\(|^fun\s+main\s*\(", text, re.M))
        _jvm(text, path, index, edges, external)
    edges.pop(path, None)
    result.imports = [ImportRef(t, s) for t, s in edges.items()]
    result.external_imports = sorted(external)
    return result
