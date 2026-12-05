#!/bin/sh
# After ./start_labeling.sh: average the two judges' complexity, settle the type, write the report,
# then (after you say yes) commit and push dataset/labels.jsonl and docs/LABEL-REPORT.md.
#
#   ./finish_labeling.sh        build, show the summary, ask, then commit and push
#   ./finish_labeling.sh -n     build and show the summary only; no commit, no push
#
# complexity = (Claude + OpenAI) / 200. Where the two judges name different types the row keeps
# type null and training skips it. No API calls and no cost: it reads the run folder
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

echo "==> Combining both judges"
$PY -m imr_training.labelling finalize >/dev/null
$PY - <<'EOF2'
import json
from collections import Counter
rows = [json.loads(l) for l in open("dataset/labels.jsonl", encoding="utf-8")]
status = Counter(r["status"] for r in rows)
keep = sum(1 for r in rows if r["status"] == "ok" and r["type_agreed"])
print(f"    {len(rows):,} prompts: {status['ok']:,} answered by both, {keep:,} kept for training "
      f"({status['ok'] - keep:,} skipped, types differ), {status['failed']:,} failed, {status['pending']:,} pending")
if status["pending"]:
    print("    Some prompts are still pending: rerun ./start_labeling.sh to finish them first if you can.")
EOF2
echo "    Report: docs/LABEL-REPORT.md"

[ "$PUSH" -eq 1 ] || { echo "==> Not pushed (-n)."; exit 0; }
printf 'Commit and push dataset/labels.jsonl and docs/LABEL-REPORT.md? [y/N] '
read -r reply
case "$reply" in y | Y | yes | YES) ;; *) echo "Not pushed. The files are written; run this again to push."; exit 0 ;; esac
git add dataset/labels.jsonl docs/LABEL-REPORT.md
if git diff --cached --quiet; then
  echo "==> Nothing changed since the last push."
  exit 0
fi
git commit -q -m "Labels: both judges combined (complexity averaged, agreed types only)"
git push -q
echo "==> Pushed. Next, on the training laptop: git pull && ./start_training.sh"
