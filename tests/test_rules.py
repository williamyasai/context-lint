import json
import os
import stat

import pytest

from context_lint.cli import main
from context_lint.rules import RulesError, context_files, parse_answer
from conftest import make_repo

ANSWER = {
    "repeats": [{"summary": "both say use tabs", "locations": [
        {"file": "CLAUDE.md", "start": 1, "end": 1},
        {"file": "sub/CLAUDE.md", "start": 2, "end": 2}]}],
    "conflicts": [{"summary": "tests first vs tests last", "locations": [
        {"file": "CLAUDE.md", "start": 2, "end": 2},
        {"file": "sub/CLAUDE.md", "start": 1, "end": 1}]}],
}


def stub_claude(tmp_path, monkeypatch, stdout, code=0):
    """A fake `claude` on PATH; it saves the prompt it got and prints stdout."""
    bindir = tmp_path / "bin"
    bindir.mkdir()
    (tmp_path / "out.txt").write_text(stdout)
    exe = bindir / "claude"
    exe.write_text(f"#!/bin/sh\ncat > '{tmp_path}/prompt.txt'\n"
                   f"echo \"$@\" > '{tmp_path}/args.txt'\ncat '{tmp_path}/out.txt'\nexit {code}\n")
    exe.chmod(exe.stat().st_mode | stat.S_IEXEC)
    monkeypatch.setenv("PATH", f"{bindir}{os.pathsep}{os.environ['PATH']}")


def two_files(tmp_path):
    return make_repo(tmp_path / "r", {
        "CLAUDE.md": "Use tabs.\nWrite tests first.\n",
        "sub/CLAUDE.md": "Write tests last.\nIndent with tabs.\n",
        "src/a.py": "x = 1\n",
    })


def test_rules_lists_repeat_and_conflict(tmp_path, monkeypatch, capsys):
    stub_claude(tmp_path, monkeypatch, "```json\n" + json.dumps(ANSWER) + "\n```")
    repo = two_files(tmp_path)
    out = tmp_path / "rep"
    assert main(["rules", str(repo), "--out", str(out)]) == 0
    text = capsys.readouterr().out
    assert "REPEAT: both say use tabs [CLAUDE.md:1-1, sub/CLAUDE.md:2-2]" in text
    assert "CONFLICT: tests first vs tests last [CLAUDE.md:2-2, sub/CLAUDE.md:1-1]" in text
    rep = json.loads((out / "report.json").read_text())
    assert rep["counts"] == {"repeat": 1, "conflict": 1}
    assert rep["skipped_files"] == []
    assert "Conflicts" in (out / "report.html").read_text()
    assert "-p --model sonnet" in (tmp_path / "args.txt").read_text()
    prompt = (tmp_path / "prompt.txt").read_text()
    assert "=== FILE: sub/CLAUDE.md ===\n1: Write tests last.\n2: Indent with tabs." in prompt


def test_over_cap_stops_at_20_and_lists_skipped(tmp_path, monkeypatch, capsys):
    stub_claude(tmp_path, monkeypatch, '{"repeats": [], "conflicts": []}')
    repo = make_repo(tmp_path / "r", {f"d{i:02d}/CLAUDE.md": f"rule {i}\n" for i in range(23)})
    out = tmp_path / "rep"
    assert main(["rules", str(repo), "--out", str(out)]) == 0
    text = capsys.readouterr().out
    rep = json.loads((out / "report.json").read_text())
    assert len(rep["checked_files"]) == 20
    assert rep["skipped_files"] == [f"d{i}/CLAUDE.md" for i in (20, 21, 22)]
    assert "skipped 3 file(s)" in text and "d22/CLAUDE.md" in text
    prompt = (tmp_path / "prompt.txt").read_text()
    assert "d19/CLAUDE.md" in prompt and "d20/CLAUDE.md" not in prompt


def test_context_files_kinds(tmp_path):
    repo = make_repo(tmp_path / "r", {
        "CLAUDE.md": "a\n", "AGENTS.md": "a\n", "x/SKILL.md": "a\n",
        "agents/helper.md": "a\n", "output-styles/s.md": "a\n", "memory/m.md": "a\n",
        "README.md": "a\n", "docs/notes.md": "a\n", "src/a.py": "a\n",
    })
    assert context_files(repo) == ["AGENTS.md", "CLAUDE.md", "agents/helper.md",
                                   "memory/m.md", "output-styles/s.md", "x/SKILL.md"]


def test_rules_never_part_of_check_or_scan(tmp_path, monkeypatch):
    stub_claude(tmp_path, monkeypatch, "not json", code=1)  # would fail if called
    monkeypatch.setattr("context_lint.cli.find_copies", lambda repo, files: [])
    monkeypatch.setattr("context_lint.cli.find_dead", lambda repo, files: [])
    repo = two_files(tmp_path)
    assert main(["check", str(repo)]) == 0
    assert main(["scan", str(repo), "--out", str(tmp_path / "o")]) == 0
    assert not (tmp_path / "prompt.txt").exists()


@pytest.mark.parametrize("stdout,code,msg", [
    ("no json here", 0, "no JSON"),
    ('{"repeats": [], "conflicts": 3}', 0, "must be a list"),
    ('{"repeats": [{"summary": "s", "locations": [{"file": "CLAUDE.md", "start": 1, "end": 1}]}], "conflicts": []}', 0, "bad repeat"),
    ("", 1, "failed"),
])
def test_bad_answer_is_an_error(tmp_path, monkeypatch, capsys, stdout, code, msg):
    stub_claude(tmp_path, monkeypatch, stdout, code)
    repo = two_files(tmp_path)
    assert main(["rules", str(repo), "--out", str(tmp_path / "o")]) == 2
    assert msg in capsys.readouterr().err


def test_location_must_exist():
    bad = {"repeats": [{"summary": "s", "locations": [
        {"file": "A.md", "start": 1, "end": 1}, {"file": "A.md", "start": 5, "end": 6}]}],
        "conflicts": []}
    with pytest.raises(RulesError, match="bad location"):
        parse_answer(json.dumps(bad), {"A.md": 2})
