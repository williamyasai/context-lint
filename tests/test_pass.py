import json
import os
import stat
import subprocess

import pytest

from conftest import GIT_ENV, git, make_repo
from context_lint.cli import main
from context_lint.pass_ import plan_file, read_repo_list

SRC = ("import os\nimport sys, json\n\n\ndef unused_fn():\n    return 1\n\n\n"
       "def f():\n    return sys.argv\n    print('never')\n\n\nprint(f())\n")
CHECK = "import m\nassert m.f is not None\n"


@pytest.fixture
def fake_gh(tmp_path, monkeypatch):
    bindir = tmp_path / "bin"
    bindir.mkdir()
    log = tmp_path / "gh.log"
    gh = bindir / "gh"
    gh.write_text(f'#!/bin/sh\nprintf "%s\\n" "$*" >> {log}\n'
                  'echo https://github.com/example/r/pull/1\n')
    gh.chmod(gh.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")
    for k, v in GIT_ENV.items():
        monkeypatch.setenv(k, v)
    return log


def repo_with_remote(tmp_path, with_dev=False):
    repo = make_repo(tmp_path / "work" / "r", {"m.py": SRC, "check.py": CHECK})
    bare = tmp_path / "remote.git"
    subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(bare)], check=True)
    git(repo, "remote", "add", "origin", str(bare))
    git(repo, "push", "-q", "origin", "main")
    if with_dev:
        git(repo, "push", "-q", "origin", "main:dev")
    return repo, bare


def listfile(tmp_path, repo, cmd):
    f = tmp_path / "repos.txt"
    f.write_text(f"# comment\n{repo} | {cmd}\n")
    return f


def bare_branches(bare):
    return subprocess.run(["git", "-C", str(bare), "branch", "--list"], capture_output=True,
                          text=True, check=True).stdout


def test_plan_file_removes_only_the_unused_names():
    import vulture
    v = vulture.Vulture()
    v.scan(SRC, filename="m.py")
    items = [i for i in v.get_unused_code() if i.confidence >= 80 and i.typ in ("import", "unreachable_code")]
    new, done = plan_file(SRC, items)
    text = "".join(new)
    assert "import os" not in text and "import sys\n" in text and "json" not in text
    assert "never" not in text and "unused_fn" in text  # 60% is kept
    assert len(done) == 3


def test_read_repo_list(tmp_path):
    f = tmp_path / "l.txt"
    f.write_text("# x\n/a/b | npm test\n/c/d |\n/e/f\n\n")
    got = read_repo_list(f)
    assert [(str(e.path), e.test_cmd) for e in got] == [
        ("/a/b", "npm test"), ("/c/d", None), ("/e/f", None)]


def test_dry_run_lists_deletions_and_changes_nothing(tmp_path, fake_gh, capsys):
    repo, bare = repo_with_remote(tmp_path)
    out = tmp_path / "out"
    assert main(["pass", "--dry-run", "--repos", str(listfile(tmp_path, repo, "python3 check.py")),
                 "--out", str(out)]) == 0
    text = capsys.readouterr().out
    assert "would delete m.py:1-1 unused import 'os'" in text
    assert "3 deletion(s)" in text
    data = json.loads((out / "report.json").read_text())
    assert data["dry_run"] and len(data["repos"][0]["deletions"]) == 3
    assert (out / "report.html").exists()
    assert (repo / "m.py").read_text() == SRC
    assert "context-lint" not in bare_branches(bare) and not fake_gh.exists()


def test_pass_pushes_branch_and_opens_pr_when_tests_pass(tmp_path, fake_gh):
    repo, bare = repo_with_remote(tmp_path, with_dev=True)
    assert main(["pass", "--repos", str(listfile(tmp_path, repo, "python3 check.py")),
                 "--out", str(tmp_path / "out")]) == 0
    branch = [b.strip() for b in bare_branches(bare).splitlines() if "context-lint/deletions-" in b]
    assert len(branch) == 1
    show = subprocess.run(["git", "-C", str(bare), "show", f"{branch[0]}:m.py"],
                          capture_output=True, text=True, check=True).stdout
    assert "import os" not in show and "never" not in show and "def unused_fn" in show
    call = fake_gh.read_text()
    assert "pr create" in call and "--base dev" in call and f"--head {branch[0]}" in call
    assert not call.startswith("pr merge")
    assert (repo / "m.py").read_text() == SRC  # the owner's folder is untouched
    # dev and main on the remote are unchanged
    for b in ("main", "dev"):
        assert subprocess.run(["git", "-C", str(bare), "show", f"{b}:m.py"], capture_output=True,
                              text=True, check=True).stdout == SRC
    data = json.loads((tmp_path / "out" / "report.json").read_text())
    assert data["repos"][0]["pr"] == "https://github.com/example/r/pull/1"


def test_no_pr_when_tests_fail(tmp_path, fake_gh):
    repo, bare = repo_with_remote(tmp_path)
    assert main(["pass", "--repos", str(listfile(tmp_path, repo, "false")),
                 "--out", str(tmp_path / "out")]) == 0
    assert "context-lint" not in bare_branches(bare) and not fake_gh.exists()
    data = json.loads((tmp_path / "out" / "report.json").read_text())
    assert "tests failed" in data["repos"][0]["outcome"] and data["repos"][0]["pr"] is None


def test_no_pr_without_a_test_command(tmp_path, fake_gh):
    repo, bare = repo_with_remote(tmp_path)
    f = tmp_path / "repos.txt"
    f.write_text(f"{repo} |\n")
    assert main(["pass", "--repos", str(f), "--out", str(tmp_path / "out")]) == 0
    assert "context-lint" not in bare_branches(bare) and not fake_gh.exists()
    data = json.loads((tmp_path / "out" / "report.json").read_text())
    assert "no test command" in data["repos"][0]["outcome"]
    assert len(data["repos"][0]["deletions"]) == 3  # still in the report
