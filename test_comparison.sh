#!/bin/sh
# Is everything ready for the paid comparison? Run this first, and again after fixing anything.
#
#   ./test_comparison.sh                 every scorer
#   ./test_comparison.sh --skip openai   leave a provider out, as ./start_comparison.sh does
#
# Checks .venv and the keys in .env (names only, never values), then sends one easy and one hard prompt
# to each paid scorer (jev, gpt-6-luna, GPT-6.2 Sol, Claude Opus 5.5 and the two judges) through its
# normal API, the same way the comparison does, and scores the same two with laya on this computer.
# That covers each key, the account's access, the model, the reply format, the credit and the network,
# and shows each scorer puts the hard prompt above the easy one. Costs a few cents and saves nothing.
# Prints OK, WARN (works, but scored the two the wrong way round) or FAIL with the reason.
set -eu
cd "$(dirname "$0")"

PY=.venv/bin/python
die() { echo "test_comparison: FAIL $*" >&2; exit 1; }

[ -x "$PY" ] || die "no .venv; run ./setup.sh --dev"
[ -f .env ] || die "no .env; create it in the repo root with TYPESAFE_API_KEY=..., ANTHROPIC_API_KEY=... and OPENAI_API_KEY=..."
for key in TYPESAFE_API_KEY ANTHROPIC_API_KEY OPENAI_API_KEY; do
  grep -q "^$key=." .env || echo "note $key is missing or empty in .env (fine only if you --skip that provider)"
done

CODE=0
$PY -m imr_training.eval.compare ping --yes "$@" || CODE=$?
if [ "$CODE" -eq 0 ]; then
  echo "==> Ready. Next: ./start_comparison.sh --limit 5 (a trial, cents), then ./start_comparison.sh"
else
  echo "==> Not ready (exit $CODE): fix what the FAIL lines say, then run ./test_comparison.sh again." >&2
  exit "$CODE"
fi
