"""Dead Python found by vulture, used as a library."""
from __future__ import annotations

from pathlib import Path

import vulture

from .findings import Finding, Location, dead_fingerprint

FAIL_CONFIDENCE = 80


def find_dead(repo: Path, rel_files: list[str]) -> list[Finding]:
    """Confidence >= 80 gives "dead"; 60-79 gives "look-at" (never fails check)."""
    v = vulture.Vulture()
    for rel in rel_files:
        if not rel.endswith(".py"):
            continue
        try:
            code = (repo / rel).read_text(encoding="utf-8")
        except UnicodeDecodeError:
            continue
        v.scan(code, filename=rel)
    findings = []
    for item in v.get_unused_code():
        kind = "dead" if item.confidence >= FAIL_CONFIDENCE else "look-at"
        path = Path(item.filename).as_posix()
        findings.append(Finding(
            fingerprint=dead_fingerprint(path, item.name, item.typ),
            kind=kind,
            summary=f"unused {item.typ} '{item.name}' ({item.confidence}% sure)",
            locations=[Location(path, item.first_lineno, item.last_lineno)],
        ))
    return findings
