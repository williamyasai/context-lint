import json

from conftest import BLOCK, commit_all, make_repo

from context_lint.cli import main

OTHER = "".join(f"def g{i}(x, y):\n    z = x - y * {i + 3}\n    return z + x\n\n" for i in range(10))


def test_check_passes_after_baseline_and_fails_on_new_copy(tmp_path, capsys):
    repo = make_repo(tmp_path / "r", {"a.py": BLOCK, "b.py": BLOCK, "m.py": "import os\n"})
    assert main(["baseline", str(repo)]) == 0
    base = json.loads((repo / ".context-lint" / "baseline.json").read_text())
    assert {e["kind"] for e in base["entries"]} == {"copy", "dead"}
    assert main(["check", str(repo)]) == 0

    (repo / "c.py").write_text(OTHER)
    (repo / "d.py").write_text(OTHER)
    commit_all(repo)
    capsys.readouterr()
    assert main(["check", str(repo)]) == 1
    out = capsys.readouterr().out
    assert "NEW copy" in out and "c.py" in out and "d.py" in out


def test_check_reports_fixed_entries(tmp_path, capsys):
    repo = make_repo(tmp_path / "r", {"a.py": BLOCK, "b.py": BLOCK})
    main(["baseline", str(repo)])
    (repo / "b.py").write_text("x = 1\n")
    commit_all(repo)
    capsys.readouterr()
    assert main(["check", str(repo)]) == 0
    assert "fixed:" in capsys.readouterr().out


def test_fingerprint_ignores_line_numbers(tmp_path):
    repo = make_repo(tmp_path / "r", {"a.py": BLOCK, "b.py": BLOCK})
    main(["baseline", str(repo)])
    (repo / "a.py").write_text("# moved down\n\n" + BLOCK)
    commit_all(repo)
    assert main(["check", str(repo)]) == 0
