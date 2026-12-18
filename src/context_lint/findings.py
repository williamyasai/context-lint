"""Finding records and their fingerprints."""
from __future__ import annotations

import hashlib
import re
from dataclasses import asdict, dataclass, field


def _hash(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def copy_fingerprint(fragment: str) -> str:
    """Hash of the copied text with whitespace collapsed."""
    return "copy:" + _hash(re.sub(r"\s+", " ", fragment).strip())


def dead_fingerprint(path: str, name: str, kind: str) -> str:
    return "dead:" + _hash(f"{path}\0{name}\0{kind}")


@dataclass
class Location:
    file: str
    start: int
    end: int


@dataclass
class Finding:
    fingerprint: str
    kind: str  # "copy" | "dead" | "look-at"
    summary: str
    locations: list[Location] = field(default_factory=list)

    def to_dict(self) -> dict:
        return asdict(self)


def merge(findings: list[Finding]) -> list[Finding]:
    """One finding per fingerprint; locations of equal fingerprints are joined."""
    by_fp: dict[str, Finding] = {}
    for f in findings:
        have = by_fp.get(f.fingerprint)
        if have is None:
            by_fp[f.fingerprint] = f
            continue
        for loc in f.locations:
            if loc not in have.locations:
                have.locations.append(loc)
    return sorted(by_fp.values(), key=lambda f: (f.kind, f.fingerprint))
