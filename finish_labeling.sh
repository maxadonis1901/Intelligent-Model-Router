#!/bin/sh
# After ./start_labeling.sh: flatten the two judges' answers into the final labels, write the report,
# then (after you say yes) commit and push dataset/labels.jsonl and docs/LABEL-REPORT.md.
#
#   ./finish_labeling.sh        build, show the summary, ask, then commit and push
#   ./finish_labeling.sh -n     build and show the summary only; no commit, no push
#
# The judges' numbers only put the prompts in order; the final complexity is a prompt's place in
# that order, so a fifth of the balanced grid prompts sits in every band. Where the two judges name
# different types the row teaches complexity only. The report's first line says PASS or FAIL for
# the spread, and a FAIL is never pushed. No API calls and no cost: it reads the run folder
# (artifacts/labels/<judge prompt version>/) only.
set -eu
cd "$(dirname "$0")"

PY=.venv/bin/python
die() { echo "finish_labeling: $*" >&2; exit 1; }
PUSH=1
case "${1:-}" in
  -n | --no-push) PUSH=0 ;;
  "") ;;
  *) die "unknown argument '$1' (use: -n)" ;;
esac

[ -x "$PY" ] || die "missing .venv; run ./setup.sh"
ROOT=$($PY -m imr_training.labelling root) || die "no judge prompt is locked in project.json; run ./start_bakeoff.sh, then ./start_labeling.sh"
[ -s "$ROOT/manifest.json" ] || die "no labelling run found in $ROOT; run ./start_labeling.sh first"

echo "==> Flattening both judges into the final labels"
OUT=$($PY -m imr_training.labelling finalize) || die "not finalized (the reason is above)"
SPREAD=$(printf '%s' "$OUT" | $PY -c '
import json, sys
out = json.load(sys.stdin)
for line in out["summary"]:
    print("    " + line, file=sys.stderr)
if out["rows"].get("pending"):
    print("    Some prompts are still pending: rerun ./start_labeling.sh to finish them first if you can.",
          file=sys.stderr)
print(out["spread"])
')
echo "    Report: docs/LABEL-REPORT.md"
if [ "$SPREAD" != PASS ]; then
  echo "==> The spread FAILED: some band holds too few or too many prompts. Nothing is pushed."
  echo "    Read the first lines of docs/LABEL-REPORT.md and bring them to the next session."
  exit 1
fi

[ "$PUSH" -eq 1 ] || { echo "==> Not pushed (-n)."; exit 0; }
printf 'Commit and push dataset/labels.jsonl and docs/LABEL-REPORT.md? [y/N] '
read -r reply
case "$reply" in y | Y | yes | YES) ;; *) echo "Not pushed. The files are written; run this again to push."; exit 0 ;; esac
git add dataset/labels.jsonl docs/LABEL-REPORT.md
if git diff --cached --quiet; then
  echo "==> Nothing changed since the last push."
  exit 0
fi
git commit -q -m "Labels: both judges flattened into an even complexity spread (spread PASS)"
git push -q
echo "==> Pushed. Next, on the training laptop: git pull && ./start_training.sh"
