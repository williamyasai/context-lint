import os

from conftest import BLOCK, commit_all, git, make_repo, scan


def kinds(report, kind):
    return [f for f in report["findings"] if f["kind"] == kind]


def test_copy_found_with_files_and_lines(tmp_path):
    repo = make_repo(tmp_path / "r", {"a.py": BLOCK, "b.py": BLOCK})
    report = scan(repo, tmp_path / "out")
    [copy] = kinds(report, "copy")
    assert {loc["file"] for loc in copy["locations"]} == {"a.py", "b.py"}
    assert all(loc["start"] >= 1 and loc["end"] > loc["start"] for loc in copy["locations"])
    html = (tmp_path / "out" / "report.html").read_text()
    assert "a.py:1-" in html and "b.py:1-" in html
    assert not (repo / ".context-lint").exists()  # scan never writes into the repo


def test_dead_code_found(tmp_path):
    repo = make_repo(tmp_path / "r", {
        "m.py": "import os\n\n\ndef unused_fn():\n    return 1\n\n\nprint('hi')\n"})
    report = scan(repo, tmp_path / "out")
    [dead] = kinds(report, "dead")  # unused import: confidence 90
    assert "os" in dead["summary"] and dead["locations"][0]["file"] == "m.py"
    # unused function is confidence 60: reported as look-at only
    assert any("unused_fn" in f["summary"] for f in kinds(report, "look-at"))


def test_symlink_loop_finishes_and_counts_once(tmp_path):
    repo = make_repo(tmp_path / "r", {"a.py": BLOCK, "b.py": BLOCK})
    os.symlink("loop.py", repo / "loop.py")  # points at itself
    os.symlink("sub", repo / "sub")  # points at itself too
    commit_all(repo)
    report = scan(repo, tmp_path / "out")
    [copy] = kinds(report, "copy")
    assert len(copy["locations"]) == 2
    assert all("loop" not in loc["file"] for f in report["findings"] for loc in f["locations"])


def test_symlink_to_tracked_file_counts_once(tmp_path):
    repo = make_repo(tmp_path / "r", {"a.py": BLOCK})
    os.symlink("a.py", repo / "link.py")
    commit_all(repo)
    assert kinds(scan(repo, tmp_path / "out"), "copy") == []  # a file is not a copy of itself
    make_repo_b = repo / "b.py"
    make_repo_b.write_text(BLOCK)
    commit_all(repo)
    [copy] = kinds(scan(repo, tmp_path / "out2"), "copy")
    assert {loc["file"] for loc in copy["locations"]} == {"a.py", "b.py"}


def test_untracked_files_are_ignored(tmp_path):
    repo = make_repo(tmp_path / "r", {"a.py": BLOCK})
    (repo / "b.py").write_text(BLOCK)  # not added
    assert kinds(scan(repo, tmp_path / "out"), "copy") == []
    git(repo, "status")
