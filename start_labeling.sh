#!/bin/sh
# Label the whole dataset with both judges (Claude and OpenAI), start to finish. It asks nothing.
#
#   ./test_labeling.sh            first: is each API ready? (one short prompt per judge, under a cent)
#   ./start_labeling.sh           everything, in four steps:
#                                   1. choose the judge prompt: the bake-off (first time only, $5 to $20)
#                                   2. a smoke test, 115 prompts through the normal API (about $1)
#                                   3. every prompt through the batch APIs, batch by batch
#                                   4. the final labels and their report, then commit and push
#   ./start_labeling.sh status    where it stands and what it has spent (free)
#
# If anything stops it (the internet, an empty account, a refused key) it prints why and what to do.
# Fix that and run ./start_labeling.sh again: it continues where it stopped, from the run folders in
# artifacts/labels/, and never sends or pays for a prompt twice. A provider that stops answering is
# tried again every 5 minutes for about an hour before it stops. Ctrl-C is safe at any point.
#
# LABEL_BUDGET_USD (default 300) is a guard against a runaway bug, not a budget: the whole job is
# expected to cost $70 to $125. Keys are read from .env (ANTHROPIC_API_KEY, OPENAI_API_KEY) and
# never printed.
set -eu

# Keep the Mac awake for the whole run (macOS only; harmless elsewhere).
if [ -z "${IMR_AWAKE:-}" ] && command -v caffeinate >/dev/null 2>&1; then
  export IMR_AWAKE=1
  exec caffeinate -i /bin/sh "$0" "$@"
fi
cd "$(dirname "$0")"

PY=.venv/bin/python
LABEL="$PY -m imr_training.labelling"
BAKE="$PY -m imr_training.labelling.bakeoff"
FILES="dataset/labels.jsonl docs/LABEL-REPORT.md docs/BAKEOFF-REPORT.md project.json"
die() { echo "start_labeling: $*" >&2; exit 1; }

# Every stop: the reason in plain words, then how to continue. The detail is printed just above.
stopped() {
  case "$1" in
    3) why="a spend cap would be passed (the line above names it). Nothing over it was sent.
    Raise that cap in .env if you mean to (LABEL_BUDGET_USD, BAKEOFF_BUDGET_USD, OPENAI_BUDGET_USD)." ;;
    4) why="a provider did not answer for about an hour: the internet is down, or the provider is.
    Check the connection (and status.anthropic.com / status.openai.com)." ;;
    5) why="after a crash, the provider shows more than one batch that could be ours (named above).
    Check them in the provider's console, then bring the message to the next session." ;;
    6) why="out of credits at the provider named above.
    Top up that account (console.anthropic.com or platform.openai.com, Billing)." ;;
    7) why="the provider rejected two batches in a row (usually its queue limit). Wait an hour." ;;
    12) why="the provider refused the key, the account's access or the model (named above).
    Fix it in .env or on the provider's site, then check with ./test_labeling.sh." ;;
    *) why="unexpected (exit $1). The message above says what failed." ;;
  esac
  echo "" >&2
  echo "==> STOPPED: $why" >&2
  echo "    Everything so far is saved and nothing is paid twice. Then run ./start_labeling.sh again." >&2
  exit "$1"
}

[ -x "$PY" ] || die "missing .venv; run ./setup.sh --label"
case "${1:-}" in
  status)
    if $LABEL root >/dev/null 2>&1; then exec $LABEL status; else exec $BAKE status; fi ;;
  "") ;;
  *) die "unknown argument '$1' (use: status)" ;;
esac

# Preflight: keys (names only, never values) and the dataset.
[ -f .env ] || die "create .env in the repo root with ANTHROPIC_API_KEY=... and OPENAI_API_KEY=..."
for key in ANTHROPIC_API_KEY OPENAI_API_KEY; do
  grep -q "^$key=." .env || die "$key is missing or empty in .env"
done
if [ ! -s dataset/questions.jsonl ] || [ ! -s dataset/gold.jsonl ]; then
  die "dataset/questions.jsonl or dataset/gold.jsonl is missing; run git pull"
fi
echo "==> Started $(date '+%Y-%m-%d %H:%M'). Ctrl-C is safe; rerun to continue."

# 1. The judge prompt. Once locked in project.json, this step is skipped.
if ROOT=$($LABEL root 2>/dev/null); then
  echo "==> 1/4 Judge prompt $(basename "$ROOT"), chosen by the bake-off"
else
  echo "==> 1/4 Choosing the judge prompt: three versions x two judges on 600 prompts (\$5 to \$20)"
  SAMPLE=$($BAKE sample) || stopped $?
  $PY - "$SAMPLE" <<'EOF'
import json, sys
s = json.loads(sys.argv[1])
print(f"    {s['prompts']} prompts: {s['ours']} of our own, {s['embedllm']} exam questions, "
      f"{s['swebench']} GitHub issues; {s['asked_twice']} of them are asked twice")
EOF
  ESTIMATE=$($BAKE estimate) || stopped $?
  $PY - "$ESTIMATE" <<'EOF' || stopped $?
import json, sys
e = json.loads(sys.argv[1])
print(f"    to send now ${e['total_usd']:.2f} at batch prices; guard ${e['ceiling_usd']:.0f} for the bake-off, "
      f"${e['cap_usd']:.0f} for everything")
if not e["fits"]:
    print(f"    {e['refusal']}", file=sys.stderr)
    sys.exit(3)
EOF
  $BAKE run --yes || stopped $?
  CODE=0
  WINNER=$($BAKE winner) || CODE=$?
  case "$CODE" in
    0) ;;
    11)
      echo "" >&2
      echo "==> STOPPED: NO-GO. No judge prompt orders prompts by difficulty well enough to label with." >&2
      echo "    Nothing more is spent and nothing is locked. Bring docs/BAKEOFF-REPORT.md to the next" >&2
      echo "    session; running this again gives the same answer." >&2
      exit 11 ;;
    *) stopped "$CODE" ;;
  esac
  $BAKE lock || stopped $?
  ROOT=$($LABEL root) || stopped $?
  echo "    GO: judge prompt $WINNER is locked in project.json"
fi
SMOKE="$ROOT/smoke/report.json"

# 2. Smoke test: one prompt per type and level through the normal API, both judges. Run once.
if [ ! -s "$SMOKE" ]; then
  echo "==> 2/4 Smoke test: 115 prompts per judge through the normal API (about \$1)"
  $LABEL smoke --yes >/dev/null || stopped $?
else
  echo "==> 2/4 Smoke test already done"
fi
$PY - "$SMOKE" <<'EOF'
import json, sys
r = json.load(open(sys.argv[1]))
print(f"    type agreement {r['type_agreement_percent']}%, complexity rank correlation {r['spearman']}")
for name, d in r["distribution"].items():
    bands = "  ".join(f"{b} {n}" for b, n in d["bands"].items())
    print(f"    {name:7} {bands}   other {r['other_percent'][name]}%")
for w in r["spread_warnings"] + r.get("cache_warnings", []):
    print(f"    note: {w}")
if r["spread_warnings"]:
    print("    The run goes on: the final scores are flattened, and step 4 checks the spread.")
EOF

# 3. Every prompt, batch by batch, until both judges have answered all of them.
echo "==> 3/4 Labelling every prompt through the batch APIs"
$LABEL estimate >/dev/null || stopped $?
$PY - "$ROOT/estimate.json" <<'EOF' || stopped $?
import json, sys
e = json.load(open(sys.argv[1]))
for name, j in e["per_judge"].items():
    print(f"    {name:7} {j['model']:22} {j['prompts']:6} prompts left in {j['batches']} batches  ${j['usd_batch']:.2f}")
print(f"    to send now ${e['total_usd_batch']:.2f}; spent so far ${e['spent_usd']:.2f}; guard ${e['cap_usd']:.0f}")
over = [n for n, j in e["per_judge"].items() if not j.get("fits_cap", True)]
if over or not e["fits_cap"]:
    caps = "OPENAI_BUDGET_USD / ANTHROPIC_BUDGET_USD" if over else "LABEL_BUDGET_USD"
    print(f"    This would pass {caps}.", file=sys.stderr)
    sys.exit(3)
EOF
echo "    Batches finish on the providers' servers within 24 hours; a line every 5 minutes shows progress."
$LABEL run --yes || stopped $?

# 4. Flatten both judges into the final labels, write the report, then commit and push.
echo "==> 4/4 The final labels"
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
  echo "==> STOPPED: the spread FAILED (a band holds too few or too many prompts). Nothing is pushed." >&2
  echo "    Every prompt is labelled and saved; running this again gives the same answer." >&2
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
  git commit -q -m "Labels: every prompt labelled by both judges (prompt $WHICH), flattened; spread PASS" -- $PATHS \
    || stopped $?
  echo "    Committed."
fi
if git push -q; then
  echo "    Pushed."
else
  echo "    Not pushed (no network?). The commit is saved here: run git push later."
fi
echo "==> Done $(date '+%Y-%m-%d %H:%M'). Next, on the M4 Max: git pull && ./start_training.sh check"
