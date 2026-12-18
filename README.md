# context-lint

Finds copies, dead code and repeated or conflicting rules in code and context files (CLAUDE.md, skills, agents) across repos.

This step covers copies (word for word, via jscpd) and dead Python (vulture). A PR fails only on findings that are not in the repo's baseline.

## Install

Needs [uv](https://docs.astral.sh/uv/) and Node 22 (for `npx`).

```
uvx --from git+https://github.com/williamyasai/context-lint context-lint --help
```

## Commands

- `context-lint scan <repo> [--out DIR]` writes `report.json` and `report.html` to DIR (default: a new temp folder, printed at the end). Never writes into the repo.
- `context-lint baseline <repo>` writes `<repo>/.context-lint/baseline.json` from the current findings.
- `context-lint check <repo>` exits 1 and lists each finding that is not in the baseline; baseline entries that no longer match are printed as fixed; exits 0 otherwise.
- `context-lint rules <repo> [--out DIR]` sends the repo's context files (CLAUDE.md, AGENTS.md, SKILL.md, and `.md` files under `agents/`, `output-styles/`, `memory/`; tracked, real paths, each once) to `claude -p --model sonnet` and lists repeats (same rule, different words) and conflicts (rules that disagree) with files and lines. Writes the report like `scan`. At most 20 files per run (sorted by path); the skipped files are listed in the output and report. Needs `claude` on PATH and signed in. Not part of `check`; never run it in CI. Exit 2 if `claude` fails or its answer is not the expected JSON.

Only git-tracked files of types `py ts tsx js jsx mjs sh md` are scanned; symlinks are skipped and each real file is scanned once. Dead code at vulture confidence 80 or more fails `check`; 60-79 is listed in the report as "look at" only.

If npx cannot write its cache (for example in a sandbox), set `npm_config_cache` to a writable folder.

## Develop

```
uv run pytest
```
