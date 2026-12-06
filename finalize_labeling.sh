#!/bin/sh
# Step 3 of 3: the final labels and their report, then commit and push. Free: it calls no API.
#
#   ./finalize_labeling.sh
#
# Needs ./start_labeling.sh to have finished. Writes dataset/labels.jsonl and docs/LABEL-REPORT.md,
# stops if the spread fails, otherwise commits and pushes them with the bake-off report and the
# locked prompt in project.json.
set -eu
RERUN=./finalize_labeling.sh
cd "$(dirname "$0")"
. scripts/labeling-lib.sh
FILES="dataset/labels.jsonl docs/LABEL-REPORT.md docs/BAKEOFF-REPORT.md project.json"
[ -x "$PY" ] || die "missing .venv; run ./setup.sh --label"

ROOT=$($LABEL root) || stopped $?
OPEN=$($LABEL status | $PY -c 'import json, sys; s = json.load(sys.stdin); print(s["prompts"] - s["done"])')
if [ "$OPEN" != 0 ]; then
  die "$OPEN questions still need an answer from a judge. Run ./start_labeling.sh first."
fi

echo "==> The final labels"
OUT=$($LABEL finalize) || stopped $?
SPREAD=$(printf '%s' "$OUT" | $PY -c '
import json, sys
out = json.load(sys.stdin)
for line in out["summary"]:
    print("    " + line, file=sys.stderr)
print(out["spread"])
')
echo "    Report: docs/LABEL-REPORT.md"
if [ "$SPREAD" != PASS ]; then
  echo "" >&2
  echo "==> STOPPED: the spread FAILED (a band holds too few or too many questions). Nothing is pushed." >&2
  echo "    Every question is labelled and saved; running this again gives the same answer." >&2
  echo "    Bring the first lines of docs/LABEL-REPORT.md to the next session." >&2
  exit 1
fi
PATHS=""
for f in $FILES; do
  if [ -e "$f" ]; then PATHS="$PATHS $f"; fi
done
git add -- $PATHS || stopped $?
if git diff --cached --quiet -- $PATHS; then
  echo "    Nothing new to commit."
else
  WHICH=$(basename "$ROOT")
  git commit -q -m "Labels: every question labelled by both judges (prompt $WHICH), flattened; spread PASS" -- $PATHS \
    || stopped $?
  echo "    Committed."
fi
if git push -q; then
  echo "    Pushed."
else
  echo "    Not pushed (no network?). The commit is saved here: run git push later."
fi
echo "==> Done $(date '+%Y-%m-%d %H:%M'). Next, on the M4 Max: git pull && ./start_training.sh check"
