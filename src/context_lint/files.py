"""Pick the files to scan: git-tracked, not symlinks, each real file once."""
from __future__ import annotations

import os
import subprocess
from pathlib import Path

# jscpd languages: py ts tsx js jsx mjs sh md
EXTENSIONS = {".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".sh", ".md"}


def tracked_files(repo: Path) -> list[str]:
    """Repo-relative paths of files that are scanned, sorted."""
    out = subprocess.run(
        ["git", "-C", str(repo), "ls-files", "-z"],
        check=True, capture_output=True,
    ).stdout.decode("utf-8", "surrogateescape")
    seen_real: set[str] = set()
    result: list[str] = []
    for rel in sorted(p for p in out.split("\0") if p):
        if Path(rel).suffix not in EXTENSIONS:
            continue
        full = repo / rel
        if full.is_symlink():  # the real file is tracked on its own
            continue
        if not full.is_file():  # deleted in the working tree
            continue
        real = os.path.realpath(full)
        if real in seen_real:
            continue
        seen_real.add(real)
        result.append(rel)
    return result
