"""Command line: scan, baseline, check, rules, pass."""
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
from .pass_ import read_repo_list, run_pass
from .report import RULE_TITLES, write_combined_report, write_report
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


DEFAULT_REPOS = Path(__file__).resolve().parents[2] / "repos.txt"


def _rule_findings(repo: Path) -> list[Finding]:
    return find_rules(repo).findings


def _pass(args) -> int:
    repos_file = (args.repos or DEFAULT_REPOS).resolve()
    if not repos_file.is_file():
        print(f"error: repo list not found: {repos_file}", file=sys.stderr)
        return 2
    entries = read_repo_list(repos_file)
    results = run_pass(entries, run_scan, dry_run=args.dry_run,
                       rules=_rule_findings if args.rules else None)
    out = (args.out or Path(tempfile.mkdtemp(prefix="context-lint-pass-report-"))).resolve()
    write_combined_report(out, results, args.dry_run)
    for r in results:
        n = lambda k: sum(f.kind == k for f in r.findings)  # noqa: E731
        print(f"{r.repo}: {n('copy')} copies, {n('dead')} dead code, "
              f"{len(r.deletions)} deletion(s): {r.outcome}" + (f" {r.pr}" if r.pr else "")
              + (f" [{r.error}]" if r.error else ""))
        if args.dry_run:
            for d in r.deletions:
                print(f"  would delete {d.file}:{d.start}-{d.end} {d.what}")
    print(f"{len(results)} repo(s), {sum(len(r.deletions) for r in results)} deletion(s), "
          f"{sum(1 for r in results if r.pr)} PR(s) opened, "
          f"{sum(1 for r in results if r.error)} error(s)\nreport: {out / 'report.html'}")
    return 1 if any(r.error for r in results) else 0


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
    p = sub.add_parser("pass", help="scan many repos, write one report, open deletion PRs")
    p.add_argument("--repos", type=Path, default=None, help="repo list file (default: repos.txt)")
    p.add_argument("--out", type=Path, default=None)
    p.add_argument("--dry-run", action="store_true", help="list the deletions; change nothing")
    p.add_argument("--rules", action="store_true", help="also run the rules check on each repo")
    args = ap.parse_args(argv)

    if args.cmd == "pass":
        return _pass(args)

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
