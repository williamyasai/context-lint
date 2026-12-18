"""The monthly deletion pass: scan many repos, report, and open deletion PRs.

Removes only what vulture finds at 80% or more and that can be cut safely:
unused imports and unreachable code. Other 80%+ findings (for example unused
function arguments) are listed in the report but never edited.
Never merges and never pushes to the base branch: every PR waits for the owner.
"""
from __future__ import annotations

import ast
import datetime as dt
import os
import subprocess
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

import vulture

from .files import tracked_files
from .findings import Finding
from .dead import FAIL_CONFIDENCE

TEST_TIMEOUT = 1800
REMOVABLE = {"import", "unreachable_code"}


@dataclass
class RepoEntry:
    path: Path
    test_cmd: str | None


def read_repo_list(file: Path) -> list[RepoEntry]:
    """Lines of `path | test command`; `#` starts a comment; no command: report only."""
    entries = []
    for n, raw in enumerate(file.read_text(encoding="utf-8").splitlines(), 1):
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        path, _, cmd = line.partition("|")
        path, cmd = path.strip(), cmd.strip()
        if not path:
            raise ValueError(f"{file}:{n}: missing repo path")
        entries.append(RepoEntry(Path(path).expanduser(), cmd or None))
    return entries


@dataclass
class Deletion:
    file: str
    start: int
    end: int
    what: str  # e.g. "unused import 'os'"


@dataclass
class Edit:
    start: int  # 1-based, inclusive
    end: int
    replacement: list[str]


@dataclass
class RepoResult:
    repo: Path
    findings: list[Finding] = field(default_factory=list)
    rule_findings: list[Finding] | None = None
    deletions: list[Deletion] = field(default_factory=list)
    outcome: str = ""
    pr: str | None = None
    error: str | None = None


def _vulture_items(repo: Path, rel_files: list[str]) -> list:
    v = vulture.Vulture()
    for rel in rel_files:
        if not rel.endswith(".py"):
            continue
        try:
            v.scan((repo / rel).read_text(encoding="utf-8"), filename=rel)
        except UnicodeDecodeError:
            continue
    return [i for i in v.get_unused_code()
            if i.confidence >= FAIL_CONFIDENCE and i.typ in REMOVABLE]


def _ok(lines: list[str]) -> bool:
    try:
        ast.parse("".join(lines))
    except SyntaxError:
        return False
    return True


def _import_edit(lines: list[str], tree: ast.AST, line: int, names: set[str]) -> Edit | None:
    for node in ast.walk(tree):
        if isinstance(node, (ast.Import, ast.ImportFrom)) and node.lineno <= line <= node.end_lineno:
            keep = [a for a in node.names
                    if (a.asname or a.name).split(".")[0] not in names]
            if len(keep) == len(node.names):
                return None
            indent = lines[node.lineno - 1][:len(lines[node.lineno - 1]) - len(lines[node.lineno - 1].lstrip())]
            if keep:
                node.names = keep
                return Edit(node.lineno, node.end_lineno, [indent + ast.unparse(node) + "\n"])
            return Edit(node.lineno, node.end_lineno, [])
    return None


def plan_file(text: str, items: list) -> tuple[list[str], list[Deletion]]:
    """New lines of one file and the deletions made. Never leaves a file that does not parse."""
    lines = text.splitlines(keepends=True)
    tree = ast.parse(text)
    by_stmt: dict[int, set[str]] = {}
    edits: list[tuple[Edit, str]] = []
    for it in items:
        if it.typ == "import":
            by_stmt.setdefault(it.first_lineno, set()).add(it.name.split(".")[0])
        else:
            edits.append((Edit(it.first_lineno, it.last_lineno, []), "unreachable code"))
    for line, names in by_stmt.items():
        e = _import_edit(lines, tree, line, names)
        if e:
            edits.append((e, "unused import " + ", ".join(f"'{n}'" for n in sorted(names))))
    # outer-most first, so an edit inside another one is dropped
    edits.sort(key=lambda p: (p[0].start, -p[0].end))
    chosen: list[tuple[Edit, str]] = []
    for e, what in edits:
        if chosen and e.start <= chosen[-1][0].end:
            continue
        chosen.append((e, what))
    cur = lines
    done: list[Deletion] = []
    for e, what in sorted(chosen, key=lambda p: -p[0].start):
        attempt = cur[:e.start - 1] + e.replacement + cur[e.end:]
        if not _ok(attempt):  # the statement was the whole block: keep the block valid
            first = cur[e.start - 1]
            pad = first[:len(first) - len(first.lstrip())]
            attempt = cur[:e.start - 1] + [pad + "pass\n"] + cur[e.end:]
        if not _ok(attempt):
            continue
        cur = attempt
        done.append(Deletion("", e.start, e.end, what))
    done.sort(key=lambda d: d.start)
    return cur, done


def plan_deletions(repo: Path, apply: bool = False) -> list[Deletion]:
    """The deletions for a repo; written to the files only when apply is True."""
    files = tracked_files(repo)
    by_file: dict[str, list] = {}
    for it in _vulture_items(repo, files):
        if Path(it.filename).name == "__init__.py" and it.typ == "import":
            continue  # re-exports: leave them
        by_file.setdefault(Path(it.filename).as_posix(), []).append(it)
    out: list[Deletion] = []
    for rel, items in sorted(by_file.items()):
        text = (repo / rel).read_text(encoding="utf-8")
        try:
            new_lines, done = plan_file(text, items)
        except SyntaxError:
            continue
        for d in done:
            d.file = rel
        if done and apply:
            (repo / rel).write_text("".join(new_lines), encoding="utf-8")
        out += done
    return out


def _run(cmd: list[str], cwd: Path, env: dict | None = None, timeout: int = 300) -> subprocess.CompletedProcess:
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, env=env, timeout=timeout)


def _git_ok(cwd: Path, *args: str, env: dict | None = None) -> str:
    r = _run(["git", *args], cwd, env)
    if r.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {r.stderr.strip() or r.stdout.strip()}")
    return r.stdout.strip()


def make_pr(entry: RepoEntry, date: str, work: Path) -> tuple[str, str | None]:
    """Fresh clone, delete, test, and only when tests pass push a branch and open a PR.

    Returns (outcome, pr url or None). Raises RuntimeError on git or gh failure.
    """
    url = _git_ok(entry.path, "remote", "get-url", "origin")
    clone = work / entry.path.name
    _git_ok(work, "clone", "-q", url, str(clone))
    base = _git_ok(clone, "rev-parse", "--abbrev-ref", "HEAD")
    if _run(["git", "rev-parse", "--verify", "-q", "refs/remotes/origin/dev"], clone).returncode == 0:
        base = "dev"
        _git_ok(clone, "switch", "-q", "dev")
    deletions = plan_deletions(clone, apply=True)
    if not deletions:
        return "nothing to delete in a fresh clone", None
    t = subprocess.run(["bash", "-c", entry.test_cmd], cwd=clone, capture_output=True,
                       text=True, timeout=TEST_TIMEOUT)
    if t.returncode:
        tail = (t.stdout + t.stderr).strip().splitlines()[-5:]
        return "tests failed after the deletions; no PR (" + " / ".join(tail) + ")", None
    branch = f"context-lint/deletions-{date}"
    env = dict(os.environ)
    if not _run(["git", "config", "user.email"], clone).stdout.strip():
        env.update(GIT_AUTHOR_NAME="context-lint", GIT_AUTHOR_EMAIL="context-lint@users.noreply.github.com",
                   GIT_COMMITTER_NAME="context-lint", GIT_COMMITTER_EMAIL="context-lint@users.noreply.github.com")
    _git_ok(clone, "switch", "-q", "-c", branch)
    _git_ok(clone, "add", "-u")
    _git_ok(clone, "commit", "-q", "-m", "Remove dead code found by context-lint", env=env)
    _git_ok(clone, "push", "-q", "origin", branch, env=env)
    lines = [f"- `{d.file}:{d.start}-{d.end}` {d.what}" for d in deletions]
    body = ("Dead code that vulture finds at 80% or more, removed by the monthly "
            "context-lint pass. Tests passed (`" + entry.test_cmd + "`).\n\n" + "\n".join(lines)
            + "\n\nThis PR waits for the owner; nothing merges it automatically.")
    r = _run(["gh", "pr", "create", "--base", base, "--head", branch,
              "--title", f"Remove dead code (context-lint {date})", "--body", body], clone, env)
    if r.returncode:
        raise RuntimeError(f"gh pr create: {r.stderr.strip()}")
    return f"PR opened into {base}", r.stdout.strip().splitlines()[-1] if r.stdout.strip() else None


def run_pass(entries: list[RepoEntry], scan, *, dry_run: bool, rules=None,
             date: str | None = None) -> list[RepoResult]:
    """scan(repo) -> findings; rules(repo) -> findings (when --rules). One result per repo."""
    date = date or dt.date.today().isoformat()
    results = []
    for e in entries:
        res = RepoResult(e.path)
        results.append(res)
        try:
            if not e.path.is_dir():
                raise RuntimeError("folder not found")
            res.findings = scan(e.path)
            if rules is not None:
                res.rule_findings = rules(e.path)
            res.deletions = plan_deletions(e.path)
            if dry_run:
                res.outcome = "dry run: nothing changed"
            elif not res.deletions:
                res.outcome = "nothing to delete"
            elif not e.test_cmd:
                res.outcome = "no test command in the list: no PR, report only"
            else:
                with tempfile.TemporaryDirectory(prefix="context-lint-pass-") as work:
                    res.outcome, res.pr = make_pr(e, date, Path(work))
        except Exception as ex:  # one broken repo must not stop the rest
            res.error = f"{type(ex).__name__}: {ex}"
            res.outcome = "error"
    return results
