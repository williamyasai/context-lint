"""Baseline file and the check against it."""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

from .findings import Finding

BASELINE_REL = Path(".context-lint") / "baseline.json"
FAILING = ("copy", "dead")


def write_baseline(repo: Path, findings: list[Finding]) -> Path:
    path = repo / BASELINE_REL
    path.parent.mkdir(exist_ok=True)
    entries = [
        {"fingerprint": f.fingerprint, "kind": f.kind, "summary": f.summary}
        for f in findings if f.kind in FAILING
    ]
    path.write_text(json.dumps({"version": 1, "entries": entries}, indent=2) + "\n",
                    encoding="utf-8")
    return path


def read_baseline(repo: Path) -> dict[str, dict]:
    path = repo / BASELINE_REL
    if not path.is_file():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    return {e["fingerprint"]: e for e in data.get("entries", [])}


@dataclass
class CheckResult:
    new: list[Finding]
    fixed: list[dict]


def check(repo: Path, findings: list[Finding]) -> CheckResult:
    base = read_baseline(repo)
    failing = [f for f in findings if f.kind in FAILING]
    current = {f.fingerprint for f in failing}
    return CheckResult(
        new=[f for f in failing if f.fingerprint not in base],
        fixed=[e for fp, e in base.items() if fp not in current],
    )
