from __future__ import annotations

import io
import tarfile
from pathlib import Path

import pytest

from app.config import get_settings
from app.services import explainer, repo_service


def write_tree(root: Path, files: dict[str, str]) -> Path:
    for rel, content in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(content, encoding="utf-8")
    return root


def make_tarball(dest: Path, files: dict[str, str], prefix: str = "owner-repo-abc") -> Path:
    with tarfile.open(dest, "w:gz") as tar:
        for rel, content in files.items():
            data = content.encode("utf-8")
            info = tarfile.TarInfo(f"{prefix}/{rel}")
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return dest


@pytest.fixture
def settings_env(tmp_path, monkeypatch):
    cache = tmp_path / "cache"
    monkeypatch.setenv("REPO_CACHE_DIR", str(cache))
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setenv("GEMINI_MODEL", "gemini-3.8-flash")
    get_settings.cache_clear()
    repo_service._cache_for.cache_clear()
    explainer.clear_cache()
    yield get_settings()
    get_settings.cache_clear()
    repo_service._cache_for.cache_clear()
    explainer.clear_cache()


SAMPLE_REPO = {
    "README.md": "# Sample\n\nA tiny sample project.\n",
    "pyproject.toml": '[project]\nname = "sample"\ndescription = "Sample project"\ndependencies = ["requests>=2", "rich"]\n',
    "src/sample/__init__.py": '"""Sample package."""\nfrom .core import Engine\n',
    "src/sample/core.py": '"""Core engine."""\nfrom .models import Item\n\nclass Engine:\n    pass\n',
    "src/sample/models.py": '"""Data models."""\n\nclass Item:\n    pass\n',
    "src/sample/api.py": '"""HTTP API."""\nfrom sample.core import Engine\nfrom sample import models\n\ndef handler():\n    return Engine()\n',
    "src/sample/big.py": "x = 1\n" * 2500,
    "tests/test_core.py": "from sample.core import Engine\n\ndef test_engine():\n    assert Engine()\n",
}


@pytest.fixture
def analyzed_repo(settings_env, monkeypatch, tmp_path):
    """Run /api/analyze for a synthetic repo with all network access mocked."""
    from fastapi.testclient import TestClient

    from app.main import create_app
    from app.services import repo_fetcher

    archive = make_tarball(tmp_path / "sample.tar.gz", SAMPLE_REPO)
    sha = "a" * 40

    async def fake_resolve(ref, branch=None):
        return branch or ref.branch or "main", sha

    async def fake_description(ref):
        return "A synthetic test repository"

    async def fake_download(self, ref, git_ref, staging):
        staging.mkdir(parents=True, exist_ok=True)
        repo_fetcher.safe_tar_extract(archive, staging, self.max_bytes)

    monkeypatch.setattr(repo_service, "resolve_ref", fake_resolve)
    monkeypatch.setattr(repo_service, "fetch_description", fake_description)
    monkeypatch.setattr(repo_fetcher.RepoCache, "_download_tarball", fake_download)

    client = TestClient(create_app(frontend_dist=None))
    response = client.post("/api/analyze", json={"repo_url": "https://github.com/owner/repo", "include_tests": True})
    assert response.status_code == 200, response.text
    return client, response.json()
