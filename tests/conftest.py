import json
import os
import subprocess
from pathlib import Path

import pytest

from context_lint.cli import main

GIT_ENV = {
    "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
    "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com",
    "GIT_CONFIG_GLOBAL": os.devnull, "GIT_CONFIG_SYSTEM": os.devnull,
}


@pytest.fixture(autouse=True)
def npm_cache(tmp_path_factory, monkeypatch):
    """npx needs a writable cache; use a private one when the default is not."""
    default = Path.home() / ".npm" / "_npx"
    if not os.access(default.parent if default.parent.exists() else Path.home(), os.W_OK) \
            or (default.exists() and not os.access(default, os.W_OK)):
        monkeypatch.setenv("npm_config_cache", str(tmp_path_factory.mktemp("npmcache")))


def git(repo: Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(repo), *args], check=True, capture_output=True,
                   env={**os.environ, **GIT_ENV})


def make_repo(path: Path, files: dict[str, str]) -> Path:
    path.mkdir(parents=True, exist_ok=True)
    git(path, "init", "-q", "-b", "main")
    for rel, text in files.items():
        (path / rel).parent.mkdir(parents=True, exist_ok=True)
        (path / rel).write_text(text)
    git(path, "add", "-A")
    git(path, "commit", "-q", "-m", "init")
    return path


def commit_all(repo: Path) -> None:
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "more")


def scan(repo: Path, out: Path) -> dict:
    assert main(["scan", str(repo), "--out", str(out)]) == 0
    return json.loads((out / "report.json").read_text())


BLOCK = "".join(f"def f{i}(a, b):\n    c = a + b * {i}\n    return c - a\n\n" for i in range(10))
