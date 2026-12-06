#!/bin/sh
# Step 1 of 3: choose the judge prompt. It asks nothing.
#
#   ./test_labeling.sh            first: is each API ready? (one short question per judge, under a cent)
#   ./start_bakeoff.sh            three prompt versions x two judges on 600 questions; the winner is
#                                 locked in project.json. Then run ./start_labeling.sh.
#   ./start_bakeoff.sh status     where it stands and what it has spent (free)
#
# Answers are saved every 25 questions and whenever it stops. If anything stops it, it prints why;
# fix that and run it again: it asks only what is still open. Ctrl-C is safe at any point.
# Once a prompt is locked, running it again does nothing.
set -eu
RERUN=./start_bakeoff.sh
cd "$(dirname "$0")"
. scripts/labeling-lib.sh
stay_awake "$0" "$@"
trap 'stopped 130' INT

case "${1:-}" in
  status) [ -x "$PY" ] || die "missing .venv; run ./setup.sh --label"; exec $BAKE status ;;
  "") ;;
  *) die "unknown argument '$1' (use: status)" ;;
esac
preflight

if ROOT=$($LABEL root 2>/dev/null); then
  echo "==> Judge prompt $(basename "$ROOT") is already locked. Next: ./start_labeling.sh"
  exit 0
fi
echo "==> Started $(date '+%Y-%m-%d %H:%M'). Ctrl-C is safe; rerun to continue."
echo "==> Choosing the judge prompt: three versions x two judges on 600 questions"
SAMPLE=$($BAKE sample) || stopped $?
$PY - "$SAMPLE" <<'PYEOF'
import json, sys
s = json.loads(sys.argv[1])
print(f"    {s['prompts']} questions: {s['ours']} of our own, {s['embedllm']} exam questions, "
      f"{s['swebench']} GitHub issues; {s['asked_twice']} of them are asked twice")
PYEOF
$BAKE run --yes || stopped $?
CODE=0
WINNER=$($BAKE winner) || CODE=$?
case "$CODE" in
  0) ;;
  11)
    echo "" >&2
    echo "==> STOPPED: NO-GO. No judge prompt orders questions by difficulty well enough to label with." >&2
    echo "    Nothing more is spent and nothing is locked. Bring docs/BAKEOFF-REPORT.md to the next" >&2
    echo "    session; running this again gives the same answer." >&2
    exit 11 ;;
  *) stopped "$CODE" ;;
esac
$BAKE lock || stopped $?
echo "==> GO: judge prompt $WINNER is locked in project.json. Report: docs/BAKEOFF-REPORT.md"
echo "==> Done $(date '+%Y-%m-%d %H:%M'). Next: ./start_labeling.sh"
