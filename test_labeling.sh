#!/bin/sh
# Is everything ready for the labelling scripts? Run this first, and again after fixing anything.
#
#   ./test_labeling.sh
#
# Checks .venv, the two keys in .env (names only, never values) and the dataset, then sends one short
# question to each judge through its normal API, the same way the labelling does. That covers the
# key, the account's access, the model, the reply format, the credit and the network. Costs well
# under a cent and labels nothing. Prints OK or the reason for each provider.
set -eu
cd "$(dirname "$0")"

PY=.venv/bin/python
die() { echo "test_labeling: FAIL $*" >&2; exit 1; }

[ -x "$PY" ] || die "no .venv; run ./setup.sh --label"
[ -f .env ] || die "no .env; create it in the repo root with ANTHROPIC_API_KEY=... and OPENAI_API_KEY=..."
for key in ANTHROPIC_API_KEY OPENAI_API_KEY; do
  grep -q "^$key=." .env || die "$key is missing or empty in .env"
done
if [ ! -s dataset/questions.jsonl ] || [ ! -s dataset/gold.jsonl ]; then
  die "dataset/questions.jsonl or dataset/gold.jsonl is missing; run git pull"
fi
echo "OK   setup   .venv, both keys in .env, the dataset"

CODE=0
$PY -m imr_training.labelling ping --yes || CODE=$?
if [ "$CODE" -eq 0 ]; then
  echo "==> Ready. Next: ./start_bakeoff.sh (once), then ./start_labeling.sh"
else
  echo "==> Not ready (exit $CODE): fix what the FAIL line says, then run ./test_labeling.sh again." >&2
  exit "$CODE"
fi
