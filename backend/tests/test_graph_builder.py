from app.services.analyzer import analyze_repository
from app.services.analyzer.common import is_test_path

from .conftest import write_tree

REPO = {
    "pkg/__init__.py": "",
    "pkg/core.py": "from pkg import utils\n",
    "pkg/utils.py": "",
    "pkg/models.py": "from pkg.core import x\n",
    "pkg/api/routes.py": "from pkg.core import x\nfrom pkg.models import M\nfrom pkg.models import N\n",
    "pkg/config.py": "",
    "pkg/cli.py": "from pkg.core import run\n",
    "pkg/service.py": "from pkg.core import run\n",
    "docs/conf.py": "",
    "tests/test_core.py": "from pkg.core import run\n",
    "pkg/test_inline.py": "from pkg.core import run\n",
    "pkg/thing_test.py": "",
    "web/src/a.test.ts": "import { b } from './b';\n",
    "web/src/b.spec.tsx": "",
    "web/src/__tests__/c.ts": "",
    "web/src/b.ts": "export const b = 1;\n",
    "node_modules/lib/index.js": "",
    "dist/out.js": "",
    "web/vendor.min.js": "",
    "build/gen.py": "",
    ".venv/lib/site.py": "",
    "requirements.txt": "# comment\nfastapi==0.1\nhttpx[http2]>=0.27 ; python_version>'3'\n-e .\n",
    "package-lock.json": "{}",
}

TEST_FILES = {
    "tests/test_core.py", "pkg/test_inline.py", "pkg/thing_test.py",
    "web/src/a.test.ts", "web/src/b.spec.tsx", "web/src/__tests__/c.ts",
}


def test_include_tests_filtering(tmp_path):
    write_tree(tmp_path, REPO)
    with_tests = {n.path for n in analyze_repository(tmp_path, include_tests=True).nodes}
    without = {n.path for n in analyze_repository(tmp_path, include_tests=False).nodes}
    assert TEST_FILES <= with_tests
    assert not (TEST_FILES & without)
    assert "pkg/core.py" in without
    for ignored in ("node_modules/lib/index.js", "dist/out.js", "web/vendor.min.js", "build/gen.py", ".venv/lib/site.py"):
        assert ignored not in with_tests
    assert all(is_test_path(p) for p in TEST_FILES)


def test_roles_degrees_and_dedup(tmp_path):
    write_tree(tmp_path, REPO)
    result = analyze_repository(tmp_path, include_tests=True)
    nodes = {n.path: n for n in result.nodes}
    edges = {e.id: e for e in result.edges}

    # duplicate imports of the same target are merged and their symbols aggregated
    assert edges["pkg/api/routes.py->pkg/models.py"].symbols == ["M", "N"]
    assert len([e for e in result.edges if e.id == "pkg/api/routes.py->pkg/models.py"]) == 1
    assert all(e.kind == "import" and e.id == f"{e.source}->{e.target}" for e in result.edges)
    assert nodes["pkg/core.py"].in_degree == 6
    assert nodes["pkg/core.py"].out_degree == 1
    assert nodes["pkg/api/routes.py"].out_degree == 2
    assert sum(n.in_degree for n in result.nodes) == sum(n.out_degree for n in result.nodes) == len(result.edges)
    assert result.stats.total_edges == len(result.edges)
    assert result.stats.total_files == len(result.nodes)

    assert nodes["pkg/core.py"].role == "core"
    assert nodes["pkg/utils.py"].role == "util"
    assert nodes["pkg/models.py"].role == "model"
    assert nodes["pkg/api/routes.py"].role == "api"
    assert nodes["pkg/config.py"].role == "config"
    assert nodes["pkg/cli.py"].role == "entrypoint"
    assert nodes["tests/test_core.py"].role == "test"
    assert nodes["docs/conf.py"].role == "docs"
    assert nodes["pkg/service.py"].role == "module"
    assert nodes["pkg/api/routes.py"].directory == "pkg/api"
    assert nodes["pkg/api/routes.py"].label == "routes.py"
    assert result.stats.external_dependencies == ["fastapi", "httpx"]


def test_max_files_limit_prefers_source(tmp_path):
    files = {f"pkg/m{i}.py": "" for i in range(10)}
    files.update({f"tests/test_{i}.py": "" for i in range(10)})
    write_tree(tmp_path, files)
    result = analyze_repository(tmp_path, include_tests=True, max_files=10)
    assert {n.path for n in result.nodes} == {f"pkg/m{i}.py" for i in range(10)}
