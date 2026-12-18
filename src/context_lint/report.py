"""report.json and report.html."""
from __future__ import annotations

import html
import json
from pathlib import Path

from .findings import Finding

TITLES = {
    "copy": "Copies (same text in two places)",
    "dead": "Dead code (vulture, confidence 80+)",
    "look-at": "Look at (vulture, confidence 60-79; never fails check)",
}


RULE_TITLES = {
    "repeat": "Repeats (same rule in different words)",
    "conflict": "Conflicts (rules that disagree)",
}


def write_report(out: Path, repo: Path, findings: list[Finding],
                 titles: dict[str, str] = TITLES,
                 checked: list[str] | None = None,
                 skipped: list[str] | None = None) -> None:
    """checked/skipped (file lists) are written only when given (rules report)."""
    out.mkdir(parents=True, exist_ok=True)
    data: dict = {
        "repo": str(repo),
        "counts": {k: sum(f.kind == k for f in findings) for k in titles},
        "findings": [f.to_dict() for f in findings],
    }
    if checked is not None:
        data["checked_files"] = checked
    if skipped is not None:
        data["skipped_files"] = skipped
    (out / "report.json").write_text(json.dumps(data, indent=2), encoding="utf-8")
    (out / "report.html").write_text(
        render_html(repo, findings, titles, checked, skipped), encoding="utf-8")


def render_html(repo: Path, findings: list[Finding], titles: dict[str, str] = TITLES,
                checked: list[str] | None = None,
                skipped: list[str] | None = None) -> str:
    esc = html.escape
    parts = [
        "<!doctype html><meta charset='utf-8'><title>context-lint report</title>",
        "<style>body{font-family:sans-serif;max-width:60rem;margin:2rem auto}"
        "li{margin:.4rem 0}code{background:#eee;padding:0 .2rem}</style>",
        f"<h1>context-lint report</h1><p>Repo: <code>{esc(str(repo))}</code></p>",
    ]
    for label, files in (("Files checked", checked), ("Files skipped (over the cap)", skipped)):
        if files is not None:
            parts.append(f"<h2>{label}: {len(files)}</h2><ul>")
            parts += [f"<li><code>{esc(f)}</code></li>" for f in files]
            parts.append("</ul>")
    for kind, title in titles.items():
        items = [f for f in findings if f.kind == kind]
        parts.append(f"<h2>{esc(title)}: {len(items)}</h2><ul>")
        for f in items:
            locs = ", ".join(
                f"<code>{esc(loc.file)}:{loc.start}-{loc.end}</code>" for loc in f.locations
            )
            parts.append(f"<li>{esc(f.summary)}<br>{locs}</li>")
        parts.append("</ul>")
    return "\n".join(parts)
