"""Model check: repeated and conflicting rules in context files (`claude -p`)."""
from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath

from .files import tracked_files
from .findings import Finding, Location, _hash

MAX_FILES = 20
MODEL = "sonnet"
TIMEOUT_S = 600
CONTEXT_NAMES = {"CLAUDE.md", "AGENTS.md", "SKILL.md"}
CONTEXT_DIRS = {"agents", "output-styles", "memory"}

PROMPT = """\
You check the rules written in a repo's context files for two problems.

- repeat: two or more rules that say the same thing in different words.
- conflict: two or more rules that disagree, so following one breaks the other.

Each file below starts with a line "=== FILE: <path> ===". Every line is \
prefixed "<number>: ". Cite lines by those numbers.

Answer with JSON only, no other text, in exactly this shape:
{"repeats": [{"summary": "<one sentence>", "locations": [{"file": "<path>", "start": <line>, "end": <line>}]}],
 "conflicts": [{"summary": "<one sentence>", "locations": [{"file": "<path>", "start": <line>, "end": <line>}]}]}

Each item needs at least two locations. Use empty lists when there is nothing. \
Do not report a rule that is merely similar in topic. Report only real repeats \
and real conflicts.

"""


class RulesError(Exception):
    pass


@dataclass
class RulesResult:
    findings: list[Finding] = field(default_factory=list)
    checked: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)


def context_files(repo: Path) -> list[str]:
    """Tracked context files (same list rules as `files.tracked_files`)."""
    out = []
    for rel in tracked_files(repo):
        p = PurePosixPath(rel)
        if p.suffix == ".md" and (p.name in CONTEXT_NAMES or CONTEXT_DIRS & set(p.parts[:-1])):
            out.append(rel)
    return out


def build_prompt(repo: Path, files: list[str]) -> str:
    parts = [PROMPT]
    for rel in files:
        text = (repo / rel).read_text(encoding="utf-8", errors="replace")
        parts.append(f"=== FILE: {rel} ===")
        parts += [f"{i}: {line}" for i, line in enumerate(text.splitlines(), 1)]
    return "\n".join(parts) + "\n"


def run_claude(prompt: str) -> str:
    try:
        proc = subprocess.run(
            ["claude", "-p", "--model", MODEL], input=prompt,
            capture_output=True, text=True, timeout=TIMEOUT_S,
        )
    except FileNotFoundError as e:
        raise RulesError("`claude` is not on PATH") from e
    except subprocess.TimeoutExpired as e:
        raise RulesError(f"`claude -p` timed out after {TIMEOUT_S}s") from e
    if proc.returncode != 0:
        raise RulesError(f"`claude -p` failed ({proc.returncode}): {(proc.stderr.strip() or proc.stdout.strip())}")
    return proc.stdout


def parse_answer(text: str, line_counts: dict[str, int]) -> list[Finding]:
    """Check the model's JSON against the fixed shape; raise RulesError if off."""
    start, end = text.find("{"), text.rfind("}")
    if start < 0 or end < start:
        raise RulesError("model answer has no JSON object")
    try:
        data = json.loads(text[start:end + 1])
    except json.JSONDecodeError as e:
        raise RulesError(f"model answer is not valid JSON: {e}") from e
    if not isinstance(data, dict):
        raise RulesError("model answer is not a JSON object")
    findings: list[Finding] = []
    for key, kind in (("repeats", "repeat"), ("conflicts", "conflict")):
        items = data.get(key)
        if not isinstance(items, list):
            raise RulesError(f"model answer: '{key}' must be a list")
        for item in items:
            findings.append(_finding(kind, item, line_counts))
    return findings


def _finding(kind: str, item: object, line_counts: dict[str, int]) -> Finding:
    if not isinstance(item, dict) or not isinstance(item.get("summary"), str) \
            or not isinstance(item.get("locations"), list) or len(item["locations"]) < 2:
        raise RulesError(f"model answer: bad {kind} item: {item!r}")
    locs: list[Location] = []
    for raw in item["locations"]:
        ok = (isinstance(raw, dict) and raw.get("file") in line_counts
              and all(type(raw.get(k)) is int for k in ("start", "end")))
        if not ok or not 1 <= raw["start"] <= raw["end"] <= line_counts[raw["file"]]:
            raise RulesError(f"model answer: bad location in {kind} item: {raw!r}")
        locs.append(Location(raw["file"], raw["start"], raw["end"]))
    key = sorted((l.file, l.start, l.end) for l in locs)
    return Finding(f"{kind}:" + _hash(json.dumps(key)), kind, item["summary"], locs)


def find_rules(repo: Path, runner=run_claude) -> RulesResult:
    files = context_files(repo)
    result = RulesResult(checked=files[:MAX_FILES], skipped=files[MAX_FILES:])
    if not result.checked:
        return result
    line_counts = {
        rel: len((repo / rel).read_text(encoding="utf-8", errors="replace").splitlines())
        for rel in result.checked
    }
    answer = runner(build_prompt(repo, result.checked))
    result.findings = parse_answer(answer, line_counts)
    return result
