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


def write_report(out: Path, repo: Path, findings: list[Finding]) -> None:
    out.mkdir(parents=True, exist_ok=True)
    (out / "report.json").write_text(json.dumps({
        "repo": str(repo),
        "counts": {k: sum(f.kind == k for f in findings) for k in TITLES},
        "findings": [f.to_dict() for f in findings],
    }, indent=2), encoding="utf-8")
    (out / "report.html").write_text(render_html(repo, findings), encoding="utf-8")


def render_html(repo: Path, findings: list[Finding]) -> str:
    esc = html.escape
    parts = [
        "<!doctype html><meta charset='utf-8'><title>context-lint report</title>",
        "<style>body{font-family:sans-serif;max-width:60rem;margin:2rem auto}"
        "li{margin:.4rem 0}code{background:#eee;padding:0 .2rem}</style>",
        f"<h1>context-lint report</h1><p>Repo: <code>{esc(str(repo))}</code></p>",
    ]
    for kind, title in TITLES.items():
        items = [f for f in findings if f.kind == kind]
        parts.append(f"<h2>{esc(title)}: {len(items)}</h2><ul>")
        for f in items:
            locs = ", ".join(
                f"<code>{esc(loc.file)}:{loc.start}-{loc.end}</code>" for loc in f.locations
            )
            parts.append(f"<li>{esc(f.summary)}<br>{locs}</li>")
        parts.append("</ul>")
    return "\n".join(parts)
