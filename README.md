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
- `context-lint pass [--repos FILE] [--out DIR] [--dry-run] [--rules]` runs the monthly deletion pass over a repo list (default `repos.txt` in this repo: one `full path | test command` per line, `#` comments; a repo with no test command gets no deletion PR, only the report). It scans each repo and writes one combined `report.json` and `report.html` (copies, dead code, and rules results with `--rules`).
  - `--dry-run` lists, per repo, the deletions it would make and changes nothing.
  - Without `--dry-run`, for each repo with a test command: a fresh clone in a temp folder (never your working folder), removes dead code vulture finds at 80% or more (unused imports and unreachable code; other findings, such as unused arguments, are only reported; imports in `__init__.py` are left), runs the test command, and only if it passes pushes `context-lint/deletions-<date>` and runs `gh pr create` into `dev` (or the default branch). It never merges and never pushes to `dev` or `main`: every PR waits for the owner. Needs `git`, `gh` signed in, and the tools each repo's test command uses.
  - A repo that fails (missing folder, push or `gh` error) is recorded in the report and the pass goes on; exit 1 if any repo failed.

### Schedule

`scripts/monthly-pass.sh` runs the pass and writes the report to `~/context-lint-reports/<date>/`; before 2027-01-18 it does nothing. Crontab line (first run 2027-01-18 at 09:00, then the 18th of each month; install with `crontab -e`):

```
0 9 18 * * /home/williamyasai/code/harness/context-lint/scripts/monthly-pass.sh >> /home/williamyasai/context-lint-reports/cron.log 2>&1
```

Make sure `/home/williamyasai/context-lint-reports/` exists first (`mkdir -p`), and that the PC is on at 09:00 on the 18th.

Only git-tracked files of types `py ts tsx js jsx mjs sh md` are scanned; symlinks are skipped and each real file is scanned once. Dead code at vulture confidence 80 or more fails `check`; 60-79 is listed in the report as "look at" only.

If npx cannot write its cache (for example in a sandbox), set `npm_config_cache` to a writable folder.

## Develop

```
uv run pytest
```
