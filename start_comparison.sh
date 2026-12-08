#!/bin/sh
# The paid comparison: how well does each scorer tell easy prompts from hard ones? laya and free
# baselines against jev, the Decisions API (gpt-6-luna), Claude Opus 5.5 and GPT-6.2 Sol asked
# directly, and the two labelling judges. docs/RUNBOOK.md has the whole story.
#
#   ./start_comparison.sh plan            what it would ask and roughly cost (free)
#   ./start_comparison.sh --limit 5       a trial: 5 prompts of each set per scorer (a few cents);
#                                         `plan` then estimates from the real costs
#   ./start_comparison.sh                 everything; shows the plan and asks once before spending
#   ./start_comparison.sh --skip openai   leave out every OpenAI scorer. Also: anthropic, typesafe, or
#                                         scorers by name (jev, luna, opus, gpt, judge-claude, ...)
#   ./start_comparison.sh status          answers saved and dollars spent (free)
#   ./start_comparison.sh report          write docs/COMPARISON-REPORT.md again (free)
#
# Keys in .env, only for the providers you run: ANTHROPIC_API_KEY, OPENAI_API_KEY, TYPESAFE_API_KEY.
# Spend caps in .env, in dollars: IMR_COMPARE_CAP_ANTHROPIC (15), IMR_COMPARE_CAP_OPENAI (15),
# IMR_COMPARE_CAP_TYPESAFE (2). Answers are saved every 25 prompts; run it again to continue, nothing
# is paid twice. Ctrl-C is safe at any point.
set -eu
RERUN=./start_comparison.sh
cd "$(dirname "$0")"
. scripts/labeling-lib.sh
COMPARE="$PY -m imr_training.eval.compare"

case "${1:-}" in
  plan|status|report)
    [ -x "$PY" ] || die "missing .venv; run ./setup.sh --dev"
    cmd=$1
    shift
    exec $COMPARE "$cmd" "$@" ;;
  ""|-*) ;;
  *) die "unknown argument '$1' (use: plan, status, report, or options such as --skip openai)" ;;
esac
stay_awake "$0" "$@"
trap 'stopped 130' INT
[ -x "$PY" ] || die "missing .venv; run ./setup.sh --dev"
[ -f .env ] || die "create .env in the repo root with the keys of the providers you run"

yes=""
for arg in "$@"; do
  if [ "$arg" = "--yes" ]; then yes=1; fi
done

echo "==> Started $(date '+%Y-%m-%d %H:%M'). Ctrl-C is safe; rerun to continue."
$COMPARE plan "$@" || stopped $?
if [ -z "$yes" ]; then
  [ -t 0 ] || die "nothing spent: run it in a terminal to answer, or add --yes"
  printf '==> Spend up to the caps above? [y/N] '
  read -r answer || answer=""
  case "$answer" in
    y|Y|yes|Yes) ;;
    *) echo "==> Nothing spent."; exit 0 ;;
  esac
fi

CODE=0
$COMPARE run --yes "$@" || CODE=$?
case "$CODE" in
  0) ;;
  7)
    echo "" >&2
    echo "==> STOPPED: a spend cap was reached (named above). Everything so far is saved and in the report." >&2
    echo "    To go on, raise IMR_COMPARE_CAP_<PROVIDER> in .env and run $RERUN again." >&2
    exit 7 ;;
  12)
    echo "" >&2
    echo "==> STOPPED: a key is missing, or the provider refused the key, the account or the model (above)." >&2
    echo "    Fix it in .env or on the provider's site, or leave that provider out with --skip," >&2
    echo "    then run $RERUN again. Everything so far is saved." >&2
    exit 12 ;;
  *) stopped "$CODE" ;;
esac
echo "==> Done $(date '+%Y-%m-%d %H:%M'). Report: docs/COMPARISON-REPORT.md"
