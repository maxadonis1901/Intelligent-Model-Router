#!/bin/sh
# Runs every lint and test suite that exists in this repo. Fails if any fails.
# Rule: suites are added here as packages appear; a failing suite is never skipped.
set -eu
cd "$(dirname "$0")/.."

fail=0
run() {
  name="$1"; shift
  echo "==> $name"
  if "$@"; then echo "    ok: $name"; else echo "    FAILED: $name"; fail=1; fi
}

# Shared JSON files must parse.
json_ok() {
  for f in "$@"; do
    [ -f "$f" ] || continue
    node -e "JSON.parse(require('fs').readFileSync(process.argv[1],'utf8'))" "$f" || return 1
  done
}
run "json files parse" json_ok package.json project.json schema/*.json

# The brief and the paper records must exist.
records_ok() {
  for f in docs/SPEC.md docs/PROGRESS.md docs/DECISIONS.md docs/EXPERIMENT-LOG.md; do
    [ -s "$f" ] || { echo "missing $f"; return 1; }
  done
}
run "project records present" records_ok

# training/ (Python): lint, format, tests. Needs the project venv: python3.12 -m venv .venv && .venv/bin/pip install -e "training[dev]"
PY=.venv/bin/python
if [ -d training ]; then
  if [ ! -x "$PY" ]; then echo "training/ exists but .venv is missing: create it (see docs/TRAINING.md)"; fail=1
  else
    run "training: ruff check" "$PY" -m ruff check training
    run "training: ruff format" "$PY" -m ruff format --check training
    run "training: pytest" "$PY" -m pytest -q training/tests
  fi
fi

if [ "$fail" -ne 0 ]; then echo "checks FAILED"; exit 1; fi
echo "all checks passed"
