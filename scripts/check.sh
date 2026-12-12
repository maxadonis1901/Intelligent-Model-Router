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
run "json files parse" json_ok project.json schema/*.json

# The brief and the paper records must exist.
records_ok() {
  for f in docs/SPEC.md docs/PROGRESS.md docs/DECISIONS.md docs/EXPERIMENT-LOG.md; do
    [ -s "$f" ] || { echo "missing $f"; return 1; }
  done
}
run "project records present" records_ok

# The website: every local file it names exists, and nothing in it breaks its own CSP.
[ -d website ] && run "website: links and CSP" python3 scripts/check_site.py website

# training/ (Python): lint, format, tests. Needs the project venv: python3.12 -m venv .venv && .venv/bin/pip install -e "training[dev]"
PY=.venv/bin/python
if [ -d training ]; then
  if [ ! -x "$PY" ]; then echo "training/ exists but .venv is missing: create it (run ./setup.sh)"; fail=1
  else
    run "training: ruff check" "$PY" -m ruff check training
    run "training: ruff format" "$PY" -m ruff format --check training
    run "training: pytest" "$PY" -m pytest -q training/tests
  fi
fi

# python/ (the library): lint, format, tests. Needs: .venv/bin/pip install -e "python[dev]"
# The real-model tests run only where the pinned model is downloaded; IMR_SKIP_MODEL_TESTS=1 skips them.
if [ -d python ]; then
  if [ ! -x "$PY" ]; then echo "python/ exists but .venv is missing: create it (run ./setup.sh)"; fail=1
  elif ! "$PY" -c "import intelligent_model_router" 2>/dev/null; then
    echo "the library is not installed in .venv: .venv/bin/pip install -e \"python[dev]\""; fail=1
  else
    run "library: ruff check" "$PY" -m ruff check python
    run "library: ruff format" "$PY" -m ruff format --check python
    run "library: pytest" "$PY" -m pytest -q python/tests
    # scripts/ holds the docs generator; it follows the library's style.
    run "scripts: ruff check" "$PY" -m ruff check --config python/pyproject.toml scripts
    run "scripts: ruff format" "$PY" -m ruff format --check --config python/pyproject.toml scripts
    # The website's docs pages are built from docs/*.md: python scripts/gen_site_docs.py
    run "website: docs pages match docs/" "$PY" scripts/gen_site_docs.py --check
    # space/ is the Hugging Face demo; its logic is tested with the stand-in model (no Gradio needed).
    if [ -d space ]; then
      run "space: ruff check" "$PY" -m ruff check --config python/pyproject.toml space
      run "space: ruff format" "$PY" -m ruff format --check --config python/pyproject.toml space
      run "space: pytest" "$PY" -m pytest -q space/tests
    fi
  fi
fi

if [ "$fail" -ne 0 ]; then echo "checks FAILED"; exit 1; fi
echo "all checks passed"
