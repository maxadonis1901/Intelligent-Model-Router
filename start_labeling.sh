#!/bin/sh
# Step 2 of 3: label every question with both judges. It asks nothing.
#
#   ./start_labeling.sh           one question at a time, sent to Claude and OpenAI at once
#   ./start_labeling.sh status    where it stands and what it has spent (free)
#
# Needs a locked judge prompt (./start_bakeoff.sh). Answers are saved every 25 questions, and again
# whenever it stops. If anything stops it (the internet, an empty account, a refused key) it prints
# why and what to do. Fix that and run ./start_labeling.sh again: it reads artifacts/labels/ and asks
# only what is still open, so no question is paid for twice. A provider that stops answering is tried
# again every 5 minutes for about an hour before it stops. Ctrl-C is safe at any point.
#
# There is no spend cap: it sends everything and prints what has been spent so far. Keys are read
# from .env (ANTHROPIC_API_KEY, OPENAI_API_KEY) and never printed. When it is done: ./finalize_labeling.sh
set -eu
RERUN=./start_labeling.sh
cd "$(dirname "$0")"
. scripts/labeling-lib.sh
stay_awake "$0" "$@"
trap 'stopped 130' INT

case "${1:-}" in
  status) [ -x "$PY" ] || die "missing .venv; run ./setup.sh --label"; exec $LABEL status ;;
  "") ;;
  *) die "unknown argument '$1' (use: status)" ;;
esac
preflight

ROOT=$($LABEL root) || stopped $?
echo "==> Started $(date '+%Y-%m-%d %H:%M'). Ctrl-C is safe; rerun to continue."
echo "==> Labelling every question with judge prompt $(basename "$ROOT"): both judges at once, saved every 25"
$LABEL run --yes || stopped $?
echo "==> Done $(date '+%Y-%m-%d %H:%M'). Every question has a final answer from both judges."
echo "    Next: ./finalize_labeling.sh"
