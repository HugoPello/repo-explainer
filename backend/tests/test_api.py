from types import SimpleNamespace

import pytest
from fastapi.testclient import TestClient
from google.genai import types as genai_types

from app.config import get_settings
from app.main import create_app
from app.services import explainer
from app.services.explainer import _LLMNodeExplanation, _LLMRepoExplanation


def test_health_and_examples(settings_env):
    client = TestClient(create_app(frontend_dist=None))
    assert client.get("/api/health").json() == {"status": "ok", "llm_configured": False, "default_model": "gemini-3.8-flash"}
    examples = client.get("/api/examples").json()["examples"]
    assert len(examples) == 4
    assert all(e["url"].startswith("https://github.com/") and e["name"] and e["description"] for e in examples)


def test_health_reports_configured_key(settings_env, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "abc")
    get_settings.cache_clear()
    client = TestClient(create_app(frontend_dist=None))
    assert client.get("/api/health").json()["llm_configured"] is True


def test_cors_allows_api_key_header(settings_env):
    client = TestClient(create_app(frontend_dist=None))
    r = client.options(
        "/api/explain/node",
        headers={
            "Origin": "http://localhost:5173",
            "Access-Control-Request-Method": "POST",
            "Access-Control-Request-Headers": "X-Gemini-Api-Key, Content-Type",
        },
    )
    assert r.status_code == 200
    assert r.headers["access-control-allow-origin"] == "*"
    assert "x-gemini-api-key" in r.headers["access-control-allow-headers"].lower()


def test_analyze_contract(analyzed_repo):
    client, data = analyzed_repo
    assert data["repo_id"] == "owner__repo__" + "a" * 12
    assert (data["owner"], data["name"], data["branch"], data["commit_sha"]) == ("owner", "repo", "main", "a" * 40)
    assert data["repo_url"] == "https://github.com/owner/repo"
    assert data["description"] == "A synthetic test repository"
    stats = data["stats"]
    assert stats["languages"] == {"python": 6}
    assert stats["external_dependencies"] == ["requests", "rich"]
    assert stats["total_files"] == len(data["nodes"]) == 6
    assert stats["total_edges"] == len(data["edges"])
    node_keys = {"id", "label", "path", "directory", "language", "role", "lines", "size_bytes", "in_degree",
                 "out_degree", "symbols", "external_imports", "summary_hint"}
    assert all(set(n) == node_keys for n in data["nodes"])
    assert all(set(e) == {"id", "source", "target", "kind", "symbols"} for e in data["edges"])
    edge_ids = {e["id"] for e in data["edges"]}
    assert "src/sample/api.py->src/sample/core.py" in edge_ids
    assert "src/sample/api.py->src/sample/models.py" in edge_ids
    assert "tests/test_core.py->src/sample/core.py" in edge_ids

    # include_tests=False is cached separately and excludes tests
    no_tests = client.post("/api/analyze", json={"repo_url": "owner/repo", "include_tests": False}).json()
    assert no_tests["nodes"] and all(not n["path"].startswith("tests/") for n in no_tests["nodes"])
    # repeated request is served from the on-disk cache
    again = client.post("/api/analyze", json={"repo_url": "owner/repo.git"}).json()
    assert again == data


def test_analyze_rejects_bad_urls(settings_env):
    client = TestClient(create_app(frontend_dist=None))
    r = client.post("/api/analyze", json={"repo_url": "https://gitlab.com/a/b"})
    assert r.status_code == 400
    assert "github" in r.json()["detail"].lower()
    assert client.post("/api/analyze", json={"repo_url": "C:\\Windows"}).status_code == 400


def test_file_endpoint(analyzed_repo):
    client, data = analyzed_repo
    rid = data["repo_id"]
    r = client.get("/api/file", params={"repo_id": rid, "path": "src/sample/core.py"})
    assert r.status_code == 200
    assert r.json() == {
        "repo_id": rid,
        "path": "src/sample/core.py",
        "language": "python",
        "lines": 5,
        "truncated": False,
        "content": '"""Core engine."""\nfrom .models import Item\n\nclass Engine:\n    pass\n',
    }
    assert client.get("/api/file", params={"repo_id": rid, "path": "README.md"}).json()["language"] == "markdown"

    big = client.get("/api/file", params={"repo_id": rid, "path": "src/sample/big.py"}).json()
    assert big["truncated"] is True
    assert big["lines"] == 2500
    assert big["content"].count("\n") == 2000


@pytest.mark.parametrize(
    "path, codes",
    [
        ("../meta.json", {400, 403}),
        ("../../../../etc/passwd", {400, 403}),
        ("src/../../meta.json", {400, 403}),
        ("..\\meta.json", {400, 403}),
        ("/etc/passwd", {400, 403}),
        ("C:/Windows/win.ini", {400, 403}),
        ("missing.py", {404}),
        ("src", {400}),
    ],
)
def test_file_endpoint_rejects_traversal(analyzed_repo, path, codes):
    client, data = analyzed_repo
    r = client.get("/api/file", params={"repo_id": data["repo_id"], "path": path})
    assert r.status_code in codes, r.text


def test_file_endpoint_bad_repo_id(settings_env):
    client = TestClient(create_app(frontend_dist=None))
    assert client.get("/api/file", params={"repo_id": "../x", "path": "a.py"}).status_code == 400
    assert client.get("/api/file", params={"repo_id": "o__r__none", "path": "a.py"}).status_code == 404


def test_file_truncates_large_bytes(analyzed_repo, settings_env):
    client, data = analyzed_repo
    root = settings_env.REPO_CACHE_DIR / data["repo_id"] / "src"
    (root / "huge.txt").write_text("y" * 300_000, encoding="utf-8")
    body = client.get("/api/file", params={"repo_id": data["repo_id"], "path": "huge.txt"}).json()
    assert body["truncated"] is True
    assert body["lines"] == 1
    assert len(body["content"]) == 100 * 1024


# --------------------------------------------------------------------------- explain (Gemini mocked)
class FakeModels:
    def __init__(self):
        self.calls = []
        self.purpose = "Defines the HTTP API."
        self.overview = "A sample."

    async def generate_content(self, *, model, contents, config):
        self.calls.append({"model": model, "contents": contents, "config": config})
        if config.response_schema is _LLMNodeExplanation:
            return SimpleNamespace(parsed=_LLMNodeExplanation(
                purpose=self.purpose,
                responsibilities=["Expose handler"],
                connections=[
                    {"related_path": "src/sample/core.py", "direction": "imports", "relationship": "Uses Engine"},
                    {"related_path": "src/hallucinated.py", "direction": "imports", "relationship": "nope"},
                ],
                architectural_notes="Thin layer over core.",
            ), text=None)
        # Exercise the response.text fallback path for the repo explanation.
        payload = _LLMRepoExplanation(
            overview=self.overview,
            architecture_pattern="Layered",
            key_entrypoints=[{"path": "src/sample/api.py", "why": "HTTP"}, {"path": "nope.py", "why": "x"}],
            core_modules=[{"path": "src/sample/core.py", "why": "Engine"}],
            reading_order=[
                {"step": 2, "path": "src/sample/core.py", "reason": "b"},
                {"step": 1, "path": "src/sample/api.py", "reason": "a"},
            ],
        )
        return SimpleNamespace(parsed=None, text="```json\n" + payload.model_dump_json() + "\n```")


@pytest.fixture
def fake_gemini(monkeypatch):
    models = FakeModels()
    keys = []

    def factory(api_key):
        keys.append(api_key)
        return SimpleNamespace(aio=SimpleNamespace(models=models))

    monkeypatch.setattr(explainer, "client_factory", factory)
    return models, keys


def test_explain_requires_api_key(analyzed_repo, fake_gemini):
    client, data = analyzed_repo
    r = client.post("/api/explain/node", json={"repo_id": data["repo_id"], "path": "src/sample/api.py"})
    assert r.status_code == 400
    assert "GEMINI_API_KEY" in r.json()["detail"]
    r = client.post("/api/explain/repo", json={"repo_id": data["repo_id"]})
    assert r.status_code == 400
    assert "GEMINI_API_KEY" in r.json()["detail"]
    assert fake_gemini[0].calls == []


def test_explain_node_with_header_and_cache(analyzed_repo, fake_gemini):
    client, data = analyzed_repo
    models, keys = fake_gemini
    req = {"repo_id": data["repo_id"], "path": "src/sample/api.py"}
    first = client.post("/api/explain/node", json=req, headers={"X-Gemini-Api-Key": "user-key"})
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["cached"] is False
    assert body["model"] == "gemini-3.8-flash"
    assert body["purpose"] == "Defines the HTTP API."
    assert body["responsibilities"] == ["Expose handler"]
    assert body["architectural_notes"] == "Thin layer over core."
    # hallucinated paths are dropped
    assert body["connections"] == [{"related_path": "src/sample/core.py", "direction": "imports", "relationship": "Uses Engine"}]
    assert keys == ["user-key"]
    call = models.calls[0]
    assert "src/sample/core.py" in call["contents"] and "def handler" in call["contents"]
    assert call["config"].response_mime_type == "application/json"
    assert call["model"] == "gemini-3.8-flash"
    assert call["config"].temperature is None
    assert call["config"].thinking_config.thinking_level == genai_types.ThinkingLevel.LOW

    second = client.post("/api/explain/node", json=req).json()
    assert second["cached"] is True
    assert {k: v for k, v in second.items() if k != "cached"} == {k: v for k, v in body.items() if k != "cached"}
    assert len(models.calls) == 1

    # a different model is a different cache entry
    other = client.post("/api/explain/node", json={**req, "model": "gemini-2.5-pro"}, headers={"X-Gemini-Api-Key": "k"}).json()
    assert other["cached"] is False and other["model"] == "gemini-2.5-pro"

    missing = client.post("/api/explain/node", json={**req, "path": "nope.py"}, headers={"X-Gemini-Api-Key": "k"})
    assert missing.status_code == 404


def test_explain_repo_with_env_key_and_cache(analyzed_repo, fake_gemini, monkeypatch):
    monkeypatch.setenv("GEMINI_API_KEY", "env-key")
    get_settings.cache_clear()
    client, data = analyzed_repo
    models, keys = fake_gemini
    first = client.post("/api/explain/repo", json={"repo_id": data["repo_id"]})
    assert first.status_code == 200, first.text
    body = first.json()
    assert body["cached"] is False
    assert keys == ["env-key"]
    assert body["overview"] == "A sample."
    assert body["architecture_pattern"] == "Layered"
    assert body["key_entrypoints"] == [{"path": "src/sample/api.py", "why": "HTTP"}]
    assert body["core_modules"] == [{"path": "src/sample/core.py", "why": "Engine"}]
    assert body["reading_order"] == [
        {"step": 1, "path": "src/sample/api.py", "reason": "a"},
        {"step": 2, "path": "src/sample/core.py", "reason": "b"},
    ]
    assert "README excerpt" in models.calls[0]["contents"]
    assert "A tiny sample project." in models.calls[0]["contents"]

    second = client.post("/api/explain/repo", json={"repo_id": data["repo_id"]}).json()
    assert second["cached"] is True
    assert len(models.calls) == 1

    # disk cache survives an in-memory reset (e.g. a server restart)
    explainer.clear_cache()
    third = client.post("/api/explain/repo", json={"repo_id": data["repo_id"]}).json()
    assert third["cached"] is True
    assert len(models.calls) == 1


@pytest.mark.parametrize("code, message, expected", [
    (429, "quota exceeded", 429),
    (400, "API key not valid. Please pass a valid API key.", 401),
    (403, "permission denied", 403),
    (403, "Your API key was reported as leaked. Please use another API key.", 401),
    (401, "unauthenticated", 401),
    (404, "models/foo is not found", 422),
    (400, "bad request payload", 400),
    (500, "internal", 502),
])
def test_explain_maps_gemini_errors(analyzed_repo, monkeypatch, code, message, expected):
    from google.genai.errors import APIError

    client, data = analyzed_repo

    class Boom:
        async def generate_content(self, **kwargs):
            raise APIError(code, {"error": {"code": code, "message": message, "status": "X"}})

    monkeypatch.setattr(explainer, "client_factory", lambda key: SimpleNamespace(aio=SimpleNamespace(models=Boom())))
    r = client.post("/api/explain/repo", json={"repo_id": data["repo_id"]}, headers={"X-Gemini-Api-Key": "k"})
    assert r.status_code == expected
    assert message in r.json()["detail"]


def test_explain_node_refresh_bypasses_and_overwrites_cache(analyzed_repo, fake_gemini):
    client, data = analyzed_repo
    models, keys = fake_gemini
    req = {"repo_id": data["repo_id"], "path": "src/sample/api.py"}
    headers = {"X-Gemini-Api-Key": "k"}
    first = client.post("/api/explain/node", json=req, headers=headers).json()
    assert first["cached"] is False and first["purpose"] == "Defines the HTTP API."

    models.purpose = "Refreshed purpose."
    refreshed = client.post("/api/explain/node", json={**req, "refresh": True}, headers=headers)
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["cached"] is False
    assert refreshed.json()["purpose"] == "Refreshed purpose."
    assert len(models.calls) == 2

    # the refreshed answer replaced the cached one, in memory and on disk
    again = client.post("/api/explain/node", json=req).json()
    assert again["cached"] is True and again["purpose"] == "Refreshed purpose."
    explainer.clear_cache()
    disk = client.post("/api/explain/node", json=req).json()
    assert disk["cached"] is True and disk["purpose"] == "Refreshed purpose."
    assert len(models.calls) == 2


def test_explain_repo_refresh_bypasses_and_overwrites_cache(analyzed_repo, fake_gemini):
    client, data = analyzed_repo
    models, keys = fake_gemini
    req = {"repo_id": data["repo_id"]}
    headers = {"X-Gemini-Api-Key": "k"}
    first = client.post("/api/explain/repo", json=req, headers=headers).json()
    assert first["cached"] is False and first["overview"] == "A sample."

    models.overview = "A refreshed sample."
    refreshed = client.post("/api/explain/repo", json={**req, "refresh": True}, headers=headers)
    assert refreshed.status_code == 200, refreshed.text
    assert refreshed.json()["cached"] is False
    assert refreshed.json()["overview"] == "A refreshed sample."
    assert len(models.calls) == 2

    again = client.post("/api/explain/repo", json=req).json()
    assert again["cached"] is True and again["overview"] == "A refreshed sample."
    explainer.clear_cache()
    disk = client.post("/api/explain/repo", json=req).json()
    assert disk["cached"] is True and disk["overview"] == "A refreshed sample."
    assert len(models.calls) == 2


def test_explain_refresh_requires_api_key_even_when_cached(analyzed_repo, fake_gemini):
    client, data = analyzed_repo
    models, _ = fake_gemini
    req = {"repo_id": data["repo_id"], "path": "src/sample/api.py"}
    assert client.post("/api/explain/node", json=req, headers={"X-Gemini-Api-Key": "k"}).status_code == 200
    assert client.post("/api/explain/repo", json={"repo_id": data["repo_id"]}, headers={"X-Gemini-Api-Key": "k"}).status_code == 200

    # cached reads work without a key, but a refresh needs one
    assert client.post("/api/explain/node", json=req).json()["cached"] is True
    r = client.post("/api/explain/node", json={**req, "refresh": True})
    assert r.status_code == 400 and "GEMINI_API_KEY" in r.json()["detail"]
    r = client.post("/api/explain/repo", json={"repo_id": data["repo_id"], "refresh": True})
    assert r.status_code == 400 and "GEMINI_API_KEY" in r.json()["detail"]
    assert len(models.calls) == 2


def test_explain_unknown_repo(settings_env):
    client = TestClient(create_app(frontend_dist=None))
    r = client.post("/api/explain/repo", json={"repo_id": "o__r__missing"}, headers={"X-Gemini-Api-Key": "k"})
    assert r.status_code == 404


def test_spa_fallback(tmp_path, settings_env):
    dist = tmp_path / "dist"
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text("<html>app</html>", encoding="utf-8")
    (dist / "assets" / "app.js").write_text("console.log(1)", encoding="utf-8")
    (dist / "favicon.svg").write_text("<svg/>", encoding="utf-8")
    client = TestClient(create_app(frontend_dist=dist))
    assert client.get("/").text == "<html>app</html>"
    assert client.get("/some/route").text == "<html>app</html>"
    assert client.get("/assets/app.js").text == "console.log(1)"
    assert client.get("/favicon.svg").text == "<svg/>"
    assert client.get("/api/nope").status_code == 404
    assert client.get("/api/health").json()["status"] == "ok"


# ---------------------------------------------------------------- API key sanitization
@pytest.mark.parametrize("raw, expected", [
    ("AIzaSyRawKey123", "AIzaSyRawKey123"),
    ("  AIzaSyRawKey123\n", "AIzaSyRawKey123"),
    ('"AIzaSyQuoted"', "AIzaSyQuoted"),
    ("'AIzaSyQuoted'", "AIzaSyQuoted"),
    ("GEMINI_API_KEY=AIzaSyEnv", "AIzaSyEnv"),
    ('gemini_api_key = "AIzaSyEnvQuoted"', "AIzaSyEnvQuoted"),
    ("GOOGLE_API_KEY=AIzaSyGoogle", "AIzaSyGoogle"),
    ("Bearer AIzaSyBearer", "AIzaSyBearer"),
    ("bearer   'AIzaSyBearerQuoted' ", "AIzaSyBearerQuoted"),
    ("", ""),
])
def test_sanitize_api_key(raw, expected):
    assert explainer._sanitize_api_key(raw) == expected


def test_resolve_api_key_sanitizes_header_and_env(settings_env, monkeypatch):
    assert explainer.resolve_api_key('"AIzaHeader"', get_settings()) == "AIzaHeader"
    monkeypatch.setenv("GEMINI_API_KEY", "GEMINI_API_KEY=AIzaEnv")
    get_settings.cache_clear()
    settings = get_settings()
    # an empty / quotes-only header falls back to the (sanitized) env key
    assert explainer.resolve_api_key('""', settings) == "AIzaEnv"
    assert explainer.resolve_api_key(None, settings) == "AIzaEnv"


@pytest.mark.parametrize("bad", ["AIza abc", "AIza\tabc", "AIza\nabc", "AIza\x00abc", "AIzaéabc"])
def test_resolve_api_key_rejects_malformed(settings_env, bad):
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as info:
        explainer.resolve_api_key(bad, get_settings())
    assert info.value.status_code == 400
    assert "Malformed Gemini API key" in info.value.detail


def test_resolve_api_key_missing(settings_env):
    from fastapi import HTTPException

    with pytest.raises(HTTPException) as info:
        explainer.resolve_api_key("  ", get_settings())
    assert info.value.status_code == 400
    assert "GEMINI_API_KEY" in info.value.detail


def test_explain_rejects_malformed_header_key(analyzed_repo, fake_gemini):
    client, data = analyzed_repo
    r = client.post("/api/explain/repo", json={"repo_id": data["repo_id"]}, headers={"X-Gemini-Api-Key": "AIza abc"})
    assert r.status_code == 400 and "Malformed" in r.json()["detail"]
    assert fake_gemini[0].calls == []


def test_explain_sends_sanitized_key(analyzed_repo, fake_gemini):
    client, data = analyzed_repo
    r = client.post("/api/explain/repo", json={"repo_id": data["repo_id"]}, headers={"X-Gemini-Api-Key": "Bearer AIzaClean"})
    assert r.status_code == 200, r.text
    assert fake_gemini[1] == ["AIzaClean"]


def test_map_api_error_logs_and_names_model(caplog):
    from google.genai.errors import APIError

    exc = APIError(403, {"error": {"code": 403, "message": "Permission denied on resource", "status": "PERMISSION_DENIED"}})
    with caplog.at_level("WARNING", logger=explainer.logger.name):
        http = explainer._map_api_error(exc, model="gemini-4-hydrogen")
    assert http.status_code == 403
    assert http.detail == "Gemini permission denied for model gemini-4-hydrogen: Permission denied on resource"
    assert "model=gemini-4-hydrogen" in caplog.text and "code=403" in caplog.text
    assert explainer._map_api_error(exc).detail == "Gemini permission denied: Permission denied on resource"
    unregistered = APIError(403, {"error": {"code": 403, "message": "Method doesn't allow unregistered callers", "status": "X"}})
    assert explainer._map_api_error(unregistered).status_code == 401


# ---------------------------------------------------------------- /api/models
class FakePager:
    def __init__(self, items):
        self._items = list(items)

    def __aiter__(self):
        return self._gen()

    async def _gen(self):
        for item in self._items:
            yield item


def _m(name, actions=("generateContent",), display=None, description=None):
    return SimpleNamespace(
        name=name,
        supported_actions=list(actions) if actions is not None else None,
        display_name=display,
        description=description,
    )


@pytest.fixture
def fake_models(monkeypatch):
    state = {"items": [], "error": None, "keys": [], "configs": []}

    class Models:
        async def list(self, config=None):
            state["configs"].append(config)
            if state["error"] is not None:
                raise state["error"]
            return FakePager(state["items"])

    def factory(api_key):
        state["keys"].append(api_key)
        return SimpleNamespace(aio=SimpleNamespace(models=Models()))

    monkeypatch.setattr(explainer, "client_factory", factory)
    return state


def test_models_requires_api_key(settings_env, fake_models):
    client = TestClient(create_app(frontend_dist=None))
    r = client.get("/api/models")
    assert r.status_code == 400
    assert "GEMINI_API_KEY" in r.json()["detail"]
    assert fake_models["keys"] == []


def test_models_filters_and_orders(settings_env, fake_models):
    fake_models["items"] = [
        _m("models/gemini-2.5-pro", display="Gemini 2.5 Pro", description="Pro"),
        _m("models/gemini-3.5-flash", display="Gemini 3.5 Flash"),
        _m("models/gemini-embedding-001", actions=("embedContent",)),
        _m("models/gemini-embedding-exp"),
        _m("models/gemini-2.5-flash-preview-tts"),
        _m("models/imagen-4.0-generate"),
        _m("models/veo-3"),
        _m("models/aqa"),
        _m("models/gemini-2.5-flash-native-audio"),
        _m("models/gemini-robotics-er"),
        _m("models/gemini-2.5-computer-use-preview"),
        _m("models/gemini-bisect-test"),
        _m("models/gemma-3-27b-it", display="Gemma 3 27B"),
        _m("models/gemini-3.8-flash", display="Gemini 3.8 Flash"),
        _m("models/gemini-4-hydrogen", display="Gemini 4 Hydrogen"),
        _m("models/gemini-3.8-flash"),  # duplicate
        _m("models/gemini-no-actions", actions=None),
        _m("models/learnlm-2.0"),
        _m("models/gemini-flash-latest"),
    ]
    client = TestClient(create_app(frontend_dist=None))
    r = client.get("/api/models", headers={"X-Gemini-Api-Key": "'AIzaKey'"})
    assert r.status_code == 200, r.text
    body = r.json()
    assert fake_models["keys"] == ["AIzaKey"]
    assert fake_models["configs"] == [{"page_size": 100}]
    assert body["default_model"] == "gemini-3.8-flash"
    assert body["recommended_model"] == "gemini-3.8-flash"
    # settings.GEMINI_MODEL first, then the preference list, then alphabetical
    assert [m["id"] for m in body["models"]] == [
        "gemini-3.8-flash",
        "gemini-4-hydrogen",
        "gemini-3.5-flash",
        "gemini-flash-latest",
        "gemini-2.5-pro",
        "gemma-3-27b-it",
    ]
    by_id = {m["id"]: m for m in body["models"]}
    assert by_id["gemini-3.8-flash"]["display_name"] == "Gemini 3.8 Flash"
    assert by_id["gemini-2.5-pro"] == {"id": "gemini-2.5-pro", "display_name": "Gemini 2.5 Pro", "description": "Pro"}
    assert by_id["gemini-flash-latest"]["display_name"] == "gemini-flash-latest"


def test_models_recommended_falls_back(settings_env, fake_models):
    client = TestClient(create_app(frontend_dist=None))
    fake_models["items"] = [_m("models/gemini-2.0-pro"), _m("models/gemini-1.5-flash")]
    body = client.get("/api/models", headers={"X-Gemini-Api-Key": "k"}).json()
    assert body["recommended_model"] == "gemini-1.5-flash"
    assert [m["id"] for m in body["models"]] == ["gemini-1.5-flash", "gemini-2.0-pro"]

    fake_models["items"] = []
    body = client.get("/api/models", headers={"X-Gemini-Api-Key": "k"}).json()
    assert body == {"default_model": "gemini-3.8-flash", "recommended_model": "gemini-3.8-flash", "models": []}


@pytest.mark.parametrize("code, message, expected", [
    (400, "API key not valid. Please pass a valid API key.", 401),
    (403, "permission denied", 403),
    (403, "Your API key was reported as leaked.", 401),
    (400, "bad page size", 400),
    (429, "quota", 429),
])
def test_models_maps_upstream_errors(settings_env, fake_models, code, message, expected):
    from google.genai.errors import APIError

    fake_models["error"] = APIError(code, {"error": {"code": code, "message": message, "status": "X"}})
    client = TestClient(create_app(frontend_dist=None))
    r = client.get("/api/models", headers={"X-Gemini-Api-Key": "k"})
    assert r.status_code == expected
    assert message in r.json()["detail"]


def test_models_unexpected_error_is_502(settings_env, fake_models):
    fake_models["error"] = RuntimeError("socket closed")
    client = TestClient(create_app(frontend_dist=None))
    r = client.get("/api/models", headers={"X-Gemini-Api-Key": "k"})
    assert r.status_code == 502
    assert "socket closed" in r.json()["detail"]
