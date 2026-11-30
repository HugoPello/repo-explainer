"""Fetches GitHub repositories safely and manages the on-disk cache."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import stat
import subprocess
import tarfile
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import urlparse

import httpx

logger = logging.getLogger(__name__)

_OWNER_RE = re.compile(r"^[A-Za-z0-9](?:[A-Za-z0-9-]{0,38})$")
_REPO_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
_BRANCH_RE = re.compile(r"^[A-Za-z0-9._/+-]{1,200}$")
_SHA_RE = re.compile(r"^[0-9a-f]{40}$")
REPO_ID_RE = re.compile(r"^[A-Za-z0-9._-]{1,100}__[A-Za-z0-9._-]{1,100}__[A-Za-z0-9._-]{1,80}$")

GIT_ENV_OVERRIDES = {"GIT_TERMINAL_PROMPT": "0", "GCM_INTERACTIVE": "never", "GIT_ASKPASS": "", "SSH_ASKPASS": ""}


class RepoError(Exception):
    """An error with an HTTP status code and a user-facing message."""

    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


class UnsafeArchiveError(RepoError):
    def __init__(self, detail: str):
        super().__init__(400, detail)


class RepoTooLargeError(RepoError):
    def __init__(self, detail: str):
        super().__init__(413, detail)


@dataclass(frozen=True)
class RepoRef:
    owner: str
    repo: str
    branch: str | None = None

    @property
    def html_url(self) -> str:
        return f"https://github.com/{self.owner}/{self.repo}"

    @property
    def git_url(self) -> str:
        return f"https://github.com/{self.owner}/{self.repo}.git"


@dataclass
class RepoMeta:
    repo_id: str
    owner: str
    name: str
    repo_url: str
    branch: str
    commit_sha: str
    description: str | None = None


# --------------------------------------------------------------------------- URL parsing
def validate_branch(branch: str) -> str:
    branch = branch.strip().strip("/")
    if (
        not branch
        or not _BRANCH_RE.match(branch)
        or branch.startswith(("-", "."))
        or ".." in branch
        or "//" in branch
        or branch.endswith((".lock", "."))
    ):
        raise RepoError(400, f"Invalid branch name: {branch!r}")
    return branch


def _validate_owner_repo(owner: str, repo: str) -> tuple[str, str]:
    if repo.lower().endswith(".git"):
        repo = repo[:-4]
    if not _OWNER_RE.match(owner) or not _REPO_RE.match(repo) or repo in (".", ".."):
        raise RepoError(400, "Invalid GitHub repository. Use 'owner/repo' or 'https://github.com/owner/repo'.")
    return owner, repo


def parse_repo_url(value: str) -> RepoRef:
    """Parse and strictly validate a GitHub repository reference.

    Accepts ``owner/repo``, ``github.com/owner/repo``, ``https://github.com/owner/repo(.git)``,
    ``.../tree/<branch>`` and ``git@github.com:owner/repo.git``. Anything that is not
    github.com (other hosts, local paths, ``file://``) is rejected.
    """
    raw = (value or "").strip()
    if not raw or len(raw) > 500 or any(c in raw for c in "\\\x00\r\n\t "):
        raise RepoError(400, "Please provide a GitHub repository such as 'owner/repo'.")

    if raw.startswith("git@"):
        m = re.match(r"^git@github\.com:([^/]+)/([^/]+?)(?:\.git)?/?$", raw, re.I)
        if not m:
            raise RepoError(400, "Only github.com repositories are supported.")
        owner, repo = _validate_owner_repo(m.group(1), m.group(2))
        return RepoRef(owner, repo)

    if re.match(r"^[A-Za-z0-9][A-Za-z0-9-]*/[A-Za-z0-9._-]+$", raw) and not raw.lower().startswith(("github.com/", "www.github.com/")):
        owner, repo = raw.split("/")
        owner, repo = _validate_owner_repo(owner, repo)
        return RepoRef(owner, repo)

    candidate = raw if "://" in raw else f"https://{raw}"
    parsed = urlparse(candidate)
    if parsed.scheme not in ("http", "https"):
        raise RepoError(400, "Only https://github.com URLs are supported.")
    host = (parsed.hostname or "").lower()
    if host not in ("github.com", "www.github.com") or parsed.port not in (None, 443, 80) or parsed.username or parsed.password:
        raise RepoError(400, "Only public github.com repositories are supported.")
    segments = [s for s in parsed.path.split("/") if s]
    if len(segments) < 2:
        raise RepoError(400, "GitHub URL must include both owner and repository name.")
    owner, repo = _validate_owner_repo(segments[0], segments[1])
    branch = None
    if len(segments) >= 4 and segments[2] == "tree":
        branch = validate_branch("/".join(segments[3:]))
    elif len(segments) > 2 and segments[2] not in ("tree", "blob", "issues", "pulls", "pull", "actions", "wiki", "releases", "commits", "commit", "tags", "branches"):
        raise RepoError(400, "Unsupported GitHub URL. Use the repository URL, optionally with /tree/<branch>.")
    return RepoRef(owner, repo, branch)


def make_repo_id(owner: str, repo: str, sha_or_branch: str) -> str:
    suffix = sha_or_branch[:12] if _SHA_RE.match(sha_or_branch) else re.sub(r"[^A-Za-z0-9._-]", "-", sha_or_branch)[:60]
    return f"{owner}__{repo}__{suffix}"


def validate_repo_id(repo_id: str) -> str:
    if not REPO_ID_RE.match(repo_id or "") or ".." in repo_id:
        raise RepoError(400, "Invalid repo_id.")
    return repo_id


# --------------------------------------------------------------------------- git helpers
def _git_env() -> dict[str, str]:
    return {**os.environ, **GIT_ENV_OVERRIDES}


def _run_git(args: list[str], timeout: float = 15.0, cwd: Path | None = None) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        ["git", "-c", "credential.helper=", "-c", "core.askPass=", *args],
        capture_output=True,
        text=True,
        timeout=timeout,
        env=_git_env(),
        cwd=cwd,
        stdin=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
    )


def _ls_remote(ref: RepoRef, branch: str | None) -> tuple[str, str]:
    """Return (branch, sha) using ``git ls-remote`` (no REST rate limits)."""
    try:
        if branch is None:
            proc = _run_git(["ls-remote", "--symref", ref.git_url, "HEAD"])
        else:
            proc = _run_git(["ls-remote", ref.git_url, f"refs/heads/{branch}", f"refs/tags/{branch}", f"refs/tags/{branch}^{{}}"])
    except FileNotFoundError as exc:
        raise RepoError(500, "git executable not found") from exc
    except subprocess.TimeoutExpired as exc:
        raise RepoError(504, "Timed out contacting GitHub (git ls-remote).") from exc
    if proc.returncode != 0:
        raise RepoError(404, f"Repository {ref.owner}/{ref.repo} was not found or is not public.")

    lines = [line.split("\t") for line in proc.stdout.strip().splitlines() if "\t" in line]
    if branch is None:
        resolved_branch = None
        sha = None
        for left, right in lines:
            if left.startswith("ref: refs/heads/") and right == "HEAD":
                resolved_branch = left[len("ref: refs/heads/"):]
            elif right == "HEAD" and _SHA_RE.match(left):
                sha = left
        if not sha:
            raise RepoError(404, f"Repository {ref.owner}/{ref.repo} appears to be empty.")
        return resolved_branch or "main", sha

    by_ref = {right: left for left, right in lines}
    sha = by_ref.get(f"refs/tags/{branch}^{{}}") or by_ref.get(f"refs/heads/{branch}") or by_ref.get(f"refs/tags/{branch}")
    if sha and _SHA_RE.match(sha):
        return branch, sha
    if re.match(r"^[0-9a-f]{7,40}$", branch):
        return branch, branch  # a commit SHA; codeload accepts it directly
    raise RepoError(404, f"Branch or tag '{branch}' not found in {ref.owner}/{ref.repo}.")


async def _api_resolve(ref: RepoRef, branch: str | None) -> tuple[str, str]:
    """Fallback for hosts without git: GitHub REST API (rate limited)."""
    async with httpx.AsyncClient(timeout=15.0, follow_redirects=True, headers={"Accept": "application/vnd.github+json"}) as client:
        if branch is None:
            r = await client.get(f"https://api.github.com/repos/{ref.owner}/{ref.repo}")
            if r.status_code == 404:
                raise RepoError(404, f"Repository {ref.owner}/{ref.repo} was not found or is not public.")
            r.raise_for_status()
            branch = r.json().get("default_branch") or "main"
        r = await client.get(f"https://api.github.com/repos/{ref.owner}/{ref.repo}/commits/{branch}", headers={"Accept": "application/vnd.github.sha"})
        if r.status_code in (404, 422):
            raise RepoError(404, f"Branch '{branch}' not found in {ref.owner}/{ref.repo}.")
        r.raise_for_status()
        return branch, r.text.strip()


async def resolve_ref(ref: RepoRef, branch: str | None = None) -> tuple[str, str]:
    branch = validate_branch(branch) if branch else ref.branch
    try:
        return await asyncio.to_thread(_ls_remote, ref, branch)
    except RepoError as exc:
        if exc.status_code != 500:
            raise
    try:
        return await _api_resolve(ref, branch)
    except httpx.HTTPError as exc:
        raise RepoError(502, f"Could not reach GitHub: {exc}") from exc


async def fetch_description(ref: RepoRef) -> str | None:
    """Best-effort repository description (single REST call, failures ignored)."""
    try:
        async with httpx.AsyncClient(timeout=4.0, follow_redirects=True) as client:
            r = await client.get(f"https://api.github.com/repos/{ref.owner}/{ref.repo}", headers={"Accept": "application/vnd.github+json"})
            if r.status_code == 200:
                desc = r.json().get("description")
                return desc.strip() if isinstance(desc, str) and desc.strip() else None
    except (httpx.HTTPError, ValueError):
        pass
    return None


# --------------------------------------------------------------------------- extraction
def safe_tar_extract(archive: Path, dest: Path, max_bytes: int) -> int:
    """Extract a .tar.gz into ``dest`` refusing path traversal and skipping links.

    Symlinks and hardlinks are skipped (they break or need privileges on Windows and
    are an escape vector). Every other member goes through ``tarfile.data_filter``,
    which rejects absolute paths and ``..`` components. Returns the number of
    uncompressed bytes written.
    """
    dest = dest.resolve()
    dest.mkdir(parents=True, exist_ok=True)
    total = 0

    def _filter(member: tarfile.TarInfo, path: str) -> tarfile.TarInfo | None:
        nonlocal total
        if member.issym() or member.islnk():
            return None
        if not (member.isfile() or member.isdir()):
            return None
        try:
            member = tarfile.data_filter(member, path)
        except tarfile.FilterError as exc:
            raise UnsafeArchiveError(f"Unsafe archive entry rejected: {member.name!r}") from exc
        target = (dest / member.name).resolve()
        if not target.is_relative_to(dest):
            raise UnsafeArchiveError(f"Unsafe archive entry rejected: {member.name!r}")
        total += member.size if member.isfile() else 0
        if total > max_bytes:
            raise RepoTooLargeError(f"Repository exceeds the {max_bytes // (1024 * 1024)} MB extraction limit.")
        return member

    with tarfile.open(archive, "r:*") as tar:
        for member in tar:
            filtered = _filter(member, str(dest))
            if filtered is None:
                continue
            try:
                tar.extract(filtered, dest, filter="fully_trusted", set_attrs=False)
            except OSError as exc:
                # e.g. names that are invalid on Windows (CON, aux.js, "a:b") or MAX_PATH issues.
                logger.debug("Skipping %s: %s", member.name, exc)
    return total


def _rmtree(path: Path) -> None:
    def onexc(func, p, _exc):  # read-only files inside .git on Windows
        try:
            os.chmod(p, stat.S_IWRITE)
            func(p)
        except OSError:
            pass

    if path.exists():
        shutil.rmtree(path, onexc=onexc)


def _dir_size(path: Path) -> int:
    total = 0
    for dirpath, _dirs, files in os.walk(path):
        for f in files:
            try:
                total += (Path(dirpath) / f).lstat().st_size
            except OSError:
                pass
    return total


# --------------------------------------------------------------------------- cache
class RepoCache:
    def __init__(self, cache_dir: Path, max_bytes: int):
        self.cache_dir = cache_dir
        self.max_bytes = max_bytes
        self._locks: dict[str, asyncio.Lock] = {}

    def lock(self, repo_id: str) -> asyncio.Lock:
        return self._locks.setdefault(repo_id, asyncio.Lock())

    def repo_dir(self, repo_id: str) -> Path:
        validate_repo_id(repo_id)
        return self.cache_dir / repo_id

    def source_dir(self, repo_id: str) -> Path:
        return self.repo_dir(repo_id) / "src"

    def analysis_path(self, repo_id: str, include_tests: bool) -> Path:
        return self.repo_dir(repo_id) / ("analysis.json" if include_tests else "analysis_no_tests.json")

    def meta_path(self, repo_id: str) -> Path:
        return self.repo_dir(repo_id) / "meta.json"

    def has_source(self, repo_id: str) -> bool:
        return (self.repo_dir(repo_id) / ".complete").exists() and self.source_dir(repo_id).is_dir()

    def write_meta(self, meta: RepoMeta) -> None:
        path = self.meta_path(meta.repo_id)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(asdict(meta), indent=2), encoding="utf-8")

    def read_meta(self, repo_id: str) -> RepoMeta | None:
        try:
            return RepoMeta(**json.loads(self.meta_path(repo_id).read_text(encoding="utf-8")))
        except (OSError, ValueError, TypeError):
            return None

    def load_analysis_json(self, repo_id: str, include_tests: bool | None = None) -> dict | None:
        options = [include_tests] if include_tests is not None else [True, False]
        for opt in options:
            try:
                return json.loads(self.analysis_path(repo_id, opt).read_text(encoding="utf-8"))
            except (OSError, ValueError):
                continue
        return None

    def save_analysis_json(self, repo_id: str, include_tests: bool, payload: str) -> None:
        path = self.analysis_path(repo_id, include_tests)
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
        tmp.write_text(payload, encoding="utf-8")
        os.replace(tmp, path)

    async def ensure_source(self, ref: RepoRef, repo_id: str, git_ref: str, branch: str) -> Path:
        if self.has_source(repo_id):
            return self.source_dir(repo_id)
        repo_dir = self.repo_dir(repo_id)
        repo_dir.mkdir(parents=True, exist_ok=True)
        staging = repo_dir / f".staging-{uuid.uuid4().hex[:8]}"
        try:
            try:
                await self._download_tarball(ref, git_ref, staging)
            except (RepoTooLargeError, UnsafeArchiveError):
                raise
            except (RepoError, httpx.HTTPError, tarfile.TarError, OSError) as exc:
                logger.warning("Tarball download failed for %s (%s); falling back to git clone", repo_id, exc)
                _rmtree(staging)
                await asyncio.to_thread(self._git_clone, ref, branch, staging)
            entries = [p for p in staging.iterdir() if not p.name.startswith(".download")]
            root = entries[0] if len(entries) == 1 and entries[0].is_dir() else staging
            target = self.source_dir(repo_id)
            _rmtree(target)
            os.replace(root, target)
            (repo_dir / ".complete").write_text(git_ref, encoding="utf-8")
            return target
        finally:
            _rmtree(staging)

    async def _download_tarball(self, ref: RepoRef, git_ref: str, staging: Path) -> None:
        staging.mkdir(parents=True, exist_ok=True)
        archive = staging / ".download.tar.gz"
        url = f"https://codeload.github.com/{ref.owner}/{ref.repo}/tar.gz/{git_ref}"
        received = 0
        async with httpx.AsyncClient(follow_redirects=True, timeout=30.0) as client:
            async with client.stream("GET", url) as response:
                if response.status_code == 404:
                    raise RepoError(404, f"Could not download {ref.owner}/{ref.repo}@{git_ref}.")
                response.raise_for_status()
                declared = response.headers.get("content-length")
                if declared and declared.isdigit() and int(declared) > self.max_bytes:
                    raise RepoTooLargeError(f"Repository archive exceeds {self.max_bytes // (1024 * 1024)} MB.")
                with archive.open("wb") as fh:
                    async for chunk in response.aiter_bytes(64 * 1024):
                        received += len(chunk)
                        if received > self.max_bytes:
                            raise RepoTooLargeError(f"Repository archive exceeds {self.max_bytes // (1024 * 1024)} MB.")
                        fh.write(chunk)
        try:
            await asyncio.to_thread(safe_tar_extract, archive, staging, self.max_bytes)
        finally:
            archive.unlink(missing_ok=True)

    def _git_clone(self, ref: RepoRef, branch: str, dest: Path) -> None:
        args = ["clone", "--depth", "1", "--single-branch", "--no-tags"]
        if branch and not _SHA_RE.match(branch):
            args += ["--branch", branch]
        args += ["--", ref.git_url, str(dest)]
        try:
            proc = _run_git(args, timeout=120.0)
        except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
            raise RepoError(502, "Failed to download repository (tarball and git clone both failed).") from exc
        if proc.returncode != 0:
            raise RepoError(502, "Failed to download repository (tarball and git clone both failed).")
        _rmtree(dest / ".git")
        if _dir_size(dest) > self.max_bytes:
            raise RepoTooLargeError(f"Repository exceeds {self.max_bytes // (1024 * 1024)} MB.")
