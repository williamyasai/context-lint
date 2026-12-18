"""Copies: word-for-word duplicates found by jscpd (run through npx).

npx needs a writable cache. If the default one is not writable (for example in
a sandbox), set `npm_config_cache` to a writable folder before running.
"""
from __future__ import annotations

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from .findings import Finding, Location, copy_fingerprint


class JscpdError(RuntimeError):
    pass


def find_copies(repo: Path, rel_files: list[str]) -> list[Finding]:
    """Run jscpd over exactly `rel_files`; paths in the result are repo-relative."""
    if not rel_files:
        return []
    with tempfile.TemporaryDirectory(prefix="context-lint-") as tmp:
        mirror = Path(tmp) / "mirror"
        report_dir = Path(tmp) / "report"
        for rel in rel_files:
            dest = mirror / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(repo / rel, dest)
        report_dir.mkdir()
        proc = subprocess.run(
            ["npx", "-y", "jscpd@4", ".", "--noSymlinks",
             "--reporters", "json", "--output", str(report_dir), "--silent"],
            capture_output=True, text=True, cwd=mirror,
        )
        report = report_dir / "jscpd-report.json"
        if proc.returncode != 0 or not report.is_file():
            raise JscpdError(f"jscpd failed ({proc.returncode}): {proc.stderr.strip()[-500:]}")
        data = json.loads(report.read_text(encoding="utf-8"))
    findings = []
    for dup in data.get("duplicates", []):
        first, second = dup["firstFile"], dup["secondFile"]
        locs = [
            Location(_rel(f["name"], mirror), f["start"], f["end"])
            for f in (first, second)
        ]
        findings.append(Finding(
            fingerprint=copy_fingerprint(dup["fragment"]),
            kind="copy",
            summary=f"{dup['lines']} lines copied in {locs[0].file} and {locs[1].file}",
            locations=locs,
        ))
    return findings


def _rel(name: str, mirror: Path) -> str:
    p = Path(name)
    if p.is_absolute():
        return p.relative_to(mirror).as_posix()
    return p.as_posix()
