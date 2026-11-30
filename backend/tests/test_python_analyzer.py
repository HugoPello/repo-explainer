from app.services.analyzer import analyze_repository

from .conftest import write_tree


def _edges(result):
    return {(e.source, e.target): e.symbols for e in result.edges}


def test_relative_and_package_imports_src_layout(tmp_path):
    write_tree(tmp_path, {
        "src/pkg/__init__.py": '"""Top-level package."""\nfrom .core import run\n',
        "src/pkg/core.py": (
            '"""Core logic.\n\nMore text."""\nfrom . import helpers\nfrom .sub.deep import Deep\n'
            "import os\nimport requests\n\nclass Runner:\n    pass\n\ndef run():\n    pass\n\nLIMIT = 3\n"
        ),
        "src/pkg/helpers.py": "def helper():\n    pass\n",
        "src/pkg/sub/__init__.py": "",
        "src/pkg/sub/deep.py": "from ..helpers import helper\nfrom ... import nothing_here\n\nclass Deep:\n    pass\n",
        "src/pkg/__main__.py": "from pkg.core import run\nfrom pkg import helpers\nimport pkg.sub.deep\n\nif __name__ == '__main__':\n    run()\n",
    })
    result = analyze_repository(tmp_path)
    edges = _edges(result)

    assert edges[("src/pkg/__init__.py", "src/pkg/core.py")] == ["run"]
    assert edges[("src/pkg/core.py", "src/pkg/helpers.py")] == ["helpers"]
    assert edges[("src/pkg/core.py", "src/pkg/sub/deep.py")] == ["Deep"]
    assert edges[("src/pkg/sub/deep.py", "src/pkg/helpers.py")] == ["helper"]
    # absolute imports resolved through the src/ layout
    assert edges[("src/pkg/__main__.py", "src/pkg/core.py")] == ["run"]
    assert ("src/pkg/__main__.py", "src/pkg/helpers.py") in edges
    assert ("src/pkg/__main__.py", "src/pkg/sub/deep.py") in edges

    nodes = {n.path: n for n in result.nodes}
    core = nodes["src/pkg/core.py"]
    assert core.summary_hint == "Core logic."
    assert {(s.name, s.kind, s.line) for s in core.symbols} == {
        ("Runner", "class", 9), ("run", "function", 12), ("LIMIT", "variable", 15)
    }
    assert core.external_imports == ["requests"]  # os is stdlib
    assert nodes["src/pkg/__main__.py"].role == "entrypoint"
    assert nodes["src/pkg/__init__.py"].summary_hint == "Top-level package."
    assert all("\\" not in n.path and "\\" not in n.directory for n in result.nodes)


def test_flat_layout_and_namespace_packages(tmp_path):
    write_tree(tmp_path, {
        "app/main.py": "from app.services.users import get_user\nfrom app.db import session\n",
        "app/services/users.py": "from app.db.session import Session\n\ndef get_user():\n    pass\n",
        "app/db/__init__.py": "",
        "app/db/session.py": "class Session:\n    pass\n",
        "scripts/json.py": "x = 1\n",
        "scripts/tool.py": "import json\n",
    })
    result = analyze_repository(tmp_path)
    edges = _edges(result)
    assert ("app/main.py", "app/services/users.py") in edges
    assert edges[("app/main.py", "app/db/session.py")] == ["session"]
    assert edges[("app/services/users.py", "app/db/session.py")] == ["Session"]
    # `import json` is the stdlib, not scripts/json.py
    assert not any(src == "scripts/tool.py" for src, _ in edges)


def test_syntax_error_file_does_not_break_analysis(tmp_path):
    write_tree(tmp_path, {"ok.py": "import bad\n", "bad.py": "def broken(:\n"})
    result = analyze_repository(tmp_path)
    assert {n.path for n in result.nodes} == {"ok.py", "bad.py"}
    assert [(e.source, e.target) for e in result.edges] == [("ok.py", "bad.py")]
