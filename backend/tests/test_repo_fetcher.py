import io
import tarfile

import pytest

from app.services.repo_fetcher import (
    RepoError,
    RepoTooLargeError,
    UnsafeArchiveError,
    make_repo_id,
    parse_repo_url,
    safe_tar_extract,
    validate_repo_id,
)


@pytest.mark.parametrize(
    "value, expected",
    [
        ("pallets/click", ("pallets", "click", None)),
        ("https://github.com/pallets/click", ("pallets", "click", None)),
        ("https://github.com/pallets/click.git", ("pallets", "click", None)),
        ("github.com/pallets/click/", ("pallets", "click", None)),
        ("https://www.github.com/encode/httpx/tree/master", ("encode", "httpx", "master")),
        ("https://github.com/o/r/tree/feature/x-1", ("o", "r", "feature/x-1")),
        ("git@github.com:psf/requests.git", ("psf", "requests", None)),
    ],
)
def test_parse_repo_url_valid(value, expected):
    ref = parse_repo_url(value)
    assert (ref.owner, ref.repo, ref.branch) == expected


@pytest.mark.parametrize(
    "value",
    [
        "",
        "https://gitlab.com/a/b",
        "https://github.com.evil.com/a/b",
        "https://evil.com/github.com/a/b",
        "file:///etc/passwd",
        "C:\\repos\\thing",
        "/etc/passwd",
        "../../etc",
        "./local/repo",
        "https://user:pw@github.com/a/b",
        "https://github.com:8443/a/b",
        "https://github.com/onlyowner",
        "https://github.com/a/b/tree/--upload-pack=evil",
        "https://github.com/a/b/tree/../../x",
        "ftp://github.com/a/b",
        "a/b/c",
    ],
)
def test_parse_repo_url_rejects(value):
    with pytest.raises(RepoError):
        parse_repo_url(value)


def test_repo_id_helpers():
    assert make_repo_id("o", "r", "a" * 40) == "o__r__" + "a" * 12
    assert make_repo_id("o", "r", "feature/x") == "o__r__feature-x"
    assert validate_repo_id("o__r__abc") == "o__r__abc"
    for bad in ("../x", "o__r__..", "o/r", "", "o__r"):
        with pytest.raises(RepoError):
            validate_repo_id(bad)


def _tar(path, members):
    with tarfile.open(path, "w:gz") as tar:
        for m in members:
            kind = m.get("type", "file")
            info = tarfile.TarInfo(m["name"])
            if kind == "file":
                data = m.get("data", b"x")
                info.size = len(data)
                tar.addfile(info, io.BytesIO(data))
            else:
                info.type = {"symlink": tarfile.SYMTYPE, "hardlink": tarfile.LNKTYPE, "dir": tarfile.DIRTYPE}[kind]
                info.linkname = m.get("target", "")
                tar.addfile(info)
    return path


def test_safe_extract_skips_symlinks_and_hardlinks(tmp_path):
    archive = _tar(tmp_path / "a.tar.gz", [
        {"name": "repo", "type": "dir"},
        {"name": "repo/ok.py", "data": b"print('ok')\n"},
        {"name": "repo/link", "type": "symlink", "target": "../../../../etc/passwd"},
        {"name": "repo/abs_link", "type": "symlink", "target": "C:\\Windows\\System32"},
        {"name": "repo/hard", "type": "hardlink", "target": "repo/ok.py"},
        {"name": "repo/after.py", "data": b"y"},
    ])
    dest = tmp_path / "out"
    written = safe_tar_extract(archive, dest, 10_000)
    assert (dest / "repo" / "ok.py").read_text() == "print('ok')\n"
    assert (dest / "repo" / "after.py").exists()
    assert not (dest / "repo" / "link").exists()
    assert not (dest / "repo" / "abs_link").exists()
    assert not (dest / "repo" / "hard").exists()
    assert written == len(b"print('ok')\n") + 1


@pytest.mark.parametrize("evil", ["../evil.txt", "repo/../../evil.txt", "../../../../../../evil.txt"])
def test_safe_extract_blocks_zip_slip(tmp_path, evil):
    archive = _tar(tmp_path / "a.tar.gz", [{"name": "repo/ok.py"}, {"name": evil, "data": b"pwned"}])
    dest = tmp_path / "nested" / "out"
    with pytest.raises(UnsafeArchiveError):
        safe_tar_extract(archive, dest, 10_000)
    assert not (tmp_path / "nested" / "evil.txt").exists()
    assert not (tmp_path / "evil.txt").exists()


def test_safe_extract_absolute_member_stays_inside_dest(tmp_path):
    # The ``data`` filter strips the leading slash, so the member can only land inside dest.
    archive = _tar(tmp_path / "a.tar.gz", [{"name": "/abs_evil.txt", "data": b"pwned"}])
    dest = tmp_path / "out"
    safe_tar_extract(archive, dest, 10_000)
    assert (dest / "abs_evil.txt").read_bytes() == b"pwned"
    assert not (tmp_path / "abs_evil.txt").exists()


def test_safe_extract_enforces_size_limit(tmp_path):
    archive = _tar(tmp_path / "a.tar.gz", [
        {"name": "repo/a.bin", "data": b"0" * 600},
        {"name": "repo/b.bin", "data": b"0" * 600},
    ])
    with pytest.raises(RepoTooLargeError):
        safe_tar_extract(archive, tmp_path / "out", 1000)
