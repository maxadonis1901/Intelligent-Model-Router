#!/bin/sh
# Try the three judge prompt versions on the same 600 prompts, then say GO or NO-GO.
#
#   ./start_bakeoff.sh           draw the sample, estimate, run, report, then offer to lock the winner
#   ./start_bakeoff.sh status    where each of the six runs stands and what it has spent
#   ./start_bakeoff.sh report    write the report again from the finished runs (free)
#   ./start_bakeoff.sh -y        same as the first, without the questions (you approve up front)
#
# Costs $5 to $20 (the estimate is printed before anything is sent) and never more than
# BAKEOFF_BUDGET_USD (default 25), which sits inside LABEL_BUDGET_USD. It asks before the one step
# that spends money. Safe to stop with Ctrl-C and to rerun at any time: it picks up from the run
# folders (artifacts/labels/bakeoff-*) and never sends a prompt twice. Batches can take an hour or
# more; leave it running or rerun it later.
# On GO it offers to lock the winner in project.json. ./start_labeling.sh refuses to run until then.
# Keys are read from .env (ANTHROPIC_API_KEY, OPENAI_API_KEY) and never printed.
set -eu
cd "$(dirname "$0")"

PY=.venv/bin/python
BAKE="$PY -m imr_training.labelling.bakeoff"
REPORT=docs/BAKEOFF-REPORT.md
YES=0
die() { echo "start_bakeoff: $*" >&2; exit 1; }
# yes or no; -y answers yes
confirm() {
  [ "$YES" -eq 1 ] && return 0
  printf '%s [y/N] ' "$1"
  read -r reply
  case "$reply" in y | Y | yes | YES) return 0 ;; *) return 1 ;; esac
}

[ -x "$PY" ] || die "missing .venv; create it: python3.12 -m venv .venv && .venv/bin/pip install -e 'training[dev]'"
case "${1:-}" in
  status | report) exec $BAKE "$1" ;;
  -y | --yes) YES=1 ;;
  "") ;;
  *) die "unknown argument '$1' (use: status, report, -y)" ;;
esac

# 1. Preflight: keys (names only) and the dataset.
[ -f .env ] || die "create .env in the repo root with ANTHROPIC_API_KEY=... and OPENAI_API_KEY=..."
for key in ANTHROPIC_API_KEY OPENAI_API_KEY; do
  grep -q "^$key=." .env || die "$key is missing or empty in .env"
done
[ -s dataset/questions.jsonl ] || die "dataset/questions.jsonl is missing; run git pull"
# Keep the Mac awake while batches run (macOS only; harmless elsewhere).
AWAKE=""
command -v caffeinate >/dev/null 2>&1 && AWAKE="caffeinate -i"

# 2. The sample: drawn once, then always the same prompts.
echo "==> The sample (the first time this downloads about 280 MB of public benchmark results)"
SAMPLE=$($BAKE sample)
$PY - "$SAMPLE" <<'EOF2'
import json, sys
s = json.loads(sys.argv[1])
print(f"    {s['prompts']} prompts: {s['ours']} of our own, {s['embedllm']} exam questions, "
      f"{s['swebench']} GitHub issues; {s['asked_twice']} of them are asked twice")
print(f"    Saved: {s['file']}")
EOF2

# 3. What is left to send, from real token counts. Nothing is sent if it does not fit the caps.
echo "==> Estimating at batch prices (three versions, two judges, plus the prompts asked twice)"
ESTIMATE=$($BAKE estimate)
$PY - "$ESTIMATE" <<'EOF2'
import json, sys
e = json.loads(sys.argv[1])
for label, per_judge in e["runs"].items():
    print(f"    {label:10}" + "".join(f"  {judge} ${usd:.2f}" for judge, usd in per_judge.items()))
print(f"    to send now ${e['total_usd']:.2f}; the bake-off may spend ${e['ceiling_usd']:.0f}, "
      f"everything together ${e['cap_usd']:.0f}")
if not e["fits"]:
    raise SystemExit(f"    Not started: {e['refusal']}\n"
                     "    Nothing was sent. Raise that cap in .env only if you mean to.")
EOF2
confirm "Start (or continue) the bake-off?" || { echo "Stopped. Nothing was sent."; exit 0; }

# 4. Label the sample with every version, then measure and write the report.
echo "==> Running. Checks every 5 minutes; Ctrl-C is safe, rerun to continue."
$AWAKE $BAKE run --yes

# 5. GO: lock the winner, so labelling uses it. NO-GO: stop here.
# Only exit 11 is a NO-GO; any other failure (a crash, no report yet) stops here with its message.
WHY=$(mktemp)
CODE=0
WINNER=$($BAKE winner 2>"$WHY") || CODE=$?
case "$CODE" in
  0) rm -f "$WHY" ;;
  11)
    rm -f "$WHY"
    echo "==> NO-GO. Nothing is locked, and ./start_labeling.sh will not run. The numbers are in $REPORT."
    exit 0 ;;
  *)
    cat "$WHY" >&2; rm -f "$WHY"
    die "could not read the winner (exit $CODE); nothing is locked. Rerun ./start_bakeoff.sh." ;;
esac
confirm "Lock $WINNER as the judge prompt the dataset is labelled with?" || {
  echo "Not locked. Read $REPORT, then run this again to lock it; nothing is sent twice."
  exit 0
}
$BAKE lock

if confirm "Commit and push $REPORT and project.json?"; then
  git add "$REPORT" project.json
  if git diff --cached --quiet; then
    echo "==> Nothing changed since the last push."
  else
    git commit -q -m "Bake-off report; judge prompt $WINNER locked"
    git push -q
    echo "==> Pushed."
  fi
fi
echo "==> Done. Next: ./start_labeling.sh"
