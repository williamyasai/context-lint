"""Command line: scan, baseline, check, rules."""
from __future__ import annotations

import argparse
import sys
import tempfile
from pathlib import Path

from .baseline import check, write_baseline
from .copies import find_copies
from .dead import find_dead
from .files import tracked_files
from .findings import Finding, merge
from .report import RULE_TITLES, write_report
from .rules import RulesError, find_rules


def run_scan(repo: Path) -> list[Finding]:
    files = tracked_files(repo)
    return merge(find_copies(repo, files) + find_dead(repo, files))


def _counts(findings: list[Finding]) -> str:
    n = lambda k: sum(f.kind == k for f in findings)  # noqa: E731
    return f"{n('copy')} copies, {n('dead')} dead code, {n('look-at')} look at"


def _rules(repo: Path, out: Path | None) -> int:
    try:
        res = find_rules(repo)
    except RulesError as e:
        print(f"error: {e}", file=sys.stderr)
        return 2
    out = (out or Path(tempfile.mkdtemp(prefix="context-lint-rules-"))).resolve()
    write_report(out, repo, res.findings, RULE_TITLES, res.checked, res.skipped)
    for f in res.findings:
        locs = ", ".join(f"{l.file}:{l.start}-{l.end}" for l in f.locations)
        print(f"{f.kind.upper()}: {f.summary} [{locs}]")
    n = lambda k: sum(f.kind == k for f in res.findings)  # noqa: E731
    print(f"{n('repeat')} repeats, {n('conflict')} conflicts in {len(res.checked)} file(s)")
    if res.skipped:
        print(f"skipped {len(res.skipped)} file(s) over the cap of 20:")
        for f in res.skipped:
            print(f"  {f}")
    print(f"report: {out / 'report.html'}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(prog="context-lint")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan", help="write report.json and report.html")
    s.add_argument("repo", type=Path)
    s.add_argument("--out", type=Path, default=None)
    b = sub.add_parser("baseline", help="write .context-lint/baseline.json")
    b.add_argument("repo", type=Path)
    c = sub.add_parser("check", help="exit 1 on findings not in the baseline")
    c.add_argument("repo", type=Path)
    r = sub.add_parser("rules", help="ask a model for repeated and conflicting rules")
    r.add_argument("repo", type=Path)
    r.add_argument("--out", type=Path, default=None)
    args = ap.parse_args(argv)

    repo = args.repo.resolve()
    if args.cmd == "rules":
        return _rules(repo, args.out)
    findings = run_scan(repo)

    if args.cmd == "scan":
        out = args.out or Path(tempfile.mkdtemp(prefix="context-lint-report-"))
        write_report(out.resolve(), repo, findings)
        print(f"{_counts(findings)}\nreport: {out.resolve() / 'report.html'}")
        return 0
    if args.cmd == "baseline":
        path = write_baseline(repo, findings)
        print(f"{_counts(findings)}\nbaseline: {path}")
        return 0
    result = check(repo, findings)
    for e in result.fixed:
        print(f"fixed: {e['summary']}")
    for f in result.new:
        locs = ", ".join(f"{l.file}:{l.start}-{l.end}" for l in f.locations)
        print(f"NEW {f.kind}: {f.summary} [{locs}]")
    if result.new:
        print(f"{len(result.new)} new finding(s) not in the baseline")
        return 1
    print("ok: no new findings")
    return 0


if __name__ == "__main__":
    sys.exit(main())
