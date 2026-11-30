from app.services.analyzer import analyze_repository

from .conftest import write_tree


def test_go_rust_dart_java(tmp_path):
    write_tree(tmp_path, {
        "go.mod": "module example.com/svc\n\ngo 1.22\n\nrequire github.com/gin-gonic/gin v1.10.0\n",
        "cmd/server/main.go": (
            'package main\n\nimport (\n\t"fmt"\n\t"example.com/svc/internal/store"\n'
            '\t"github.com/gin-gonic/gin"\n)\n\nfunc main() {}\n'
        ),
        "internal/store/store.go": (
            "// Copyright 2024 Acme. All rights reserved.\n\n"
            "// Package store persists things.\npackage store\n\ntype Store struct{}\n\nfunc New() *Store { return nil }\n"
        ),
        "Cargo.toml": '[package]\nname = "tool"\n\n[dependencies]\nserde = "1"\n',
        "src/main.rs": "mod config;\nuse crate::config::Config;\nuse serde::Deserialize;\nfn main() {}\n",
        "src/config.rs": "pub struct Config {}\npub trait Load {}\n",
        "pubspec.yaml": "name: myapp\ndescription: Dart app\ndependencies:\n  http: ^1.0.0\n",
        "lib/main.dart": "import 'package:myapp/src/widget.dart';\nimport 'package:http/http.dart';\nvoid main() {}\n",
        "lib/src/widget.dart": "class MyWidget {}\n",
        "java/com/acme/App.java": (
            "package com.acme;\nimport com.acme.util.Strings;\nimport org.springframework.boot.SpringApplication;\n"
            "public class App { public static void main(String[] a) {} }\n"
        ),
        "java/com/acme/util/Strings.java": "package com.acme.util;\npublic final class Strings {}\n",
    })
    result = analyze_repository(tmp_path)
    edges = {(e.source, e.target) for e in result.edges}
    assert ("cmd/server/main.go", "internal/store/store.go") in edges
    assert ("src/main.rs", "src/config.rs") in edges
    assert ("lib/main.dart", "lib/src/widget.dart") in edges
    assert ("java/com/acme/App.java", "java/com/acme/util/Strings.java") in edges

    nodes = {n.path: n for n in result.nodes}
    assert nodes["cmd/server/main.go"].external_imports == ["github.com/gin-gonic/gin"]
    assert nodes["cmd/server/main.go"].role == "entrypoint"
    assert nodes["internal/store/store.go"].summary_hint == "Package store persists things."
    assert {s.name for s in nodes["internal/store/store.go"].symbols} == {"Store", "New"}
    assert {s.name for s in nodes["src/config.rs"].symbols} == {"Config", "Load"}
    assert nodes["lib/main.dart"].external_imports == ["http"]
    assert nodes["java/com/acme/App.java"].external_imports == ["org.springframework"]
    assert {"github.com/gin-gonic/gin", "serde", "http"} <= set(result.stats.external_dependencies)
