#!/usr/bin/env bash
# Monthly context-lint pass. Run from cron on the 18th; does nothing before 2027-01-18.
# Opens deletion PRs that wait for the owner; never merges.
set -euo pipefail
export PATH="$HOME/.local/bin:$HOME/.nvm/versions/node/v22.23.5/bin:/usr/local/bin:/usr/bin:/bin"
here="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
today="$(date +%F)"
if [[ "$today" < "2027-01-18" ]]; then
  echo "context-lint pass: not before 2027-01-18 (today $today)"
  exit 0
fi
out="${CONTEXT_LINT_REPORTS:-$HOME/context-lint-reports}/$today"
mkdir -p "$out"
cd "$here"
exec uv run --python 3.12 context-lint pass --out "$out" "$@"
