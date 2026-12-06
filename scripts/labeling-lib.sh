# Shared by start_bakeoff.sh, start_labeling.sh and finalize_labeling.sh. Sourced, never run.
# Each script sets RERUN (its own name) before sourcing this.

PY=.venv/bin/python
LABEL="$PY -m imr_training.labelling"
BAKE="$PY -m imr_training.labelling.bakeoff"
die() { echo "$RERUN: $*" >&2; exit 1; }

# Every stop: the reason in plain words, then how to continue. The detail is printed just above.
stopped() {
  case "$1" in
    4) why="a provider did not answer for about an hour: the internet is down, or the provider is.
    Check the connection (and status.anthropic.com / status.openai.com)." ;;
    6) why="out of credits at the provider named above.
    Top up that account (console.anthropic.com or platform.openai.com, Billing)." ;;
    8) why="no judge prompt is locked yet. Run ./start_bakeoff.sh first." ;;
    12) why="the provider refused the key, the account's access or the model (named above).
    Fix it in .env or on the provider's site, then check with ./test_labeling.sh." ;;
    130) why="you pressed Ctrl-C." ;;
    *) why="unexpected (exit $1). The message above says what failed." ;;
  esac
  echo "" >&2
  echo "==> STOPPED: $why" >&2
  echo "    Everything so far is saved and nothing is paid twice. Then run $RERUN again." >&2
  exit "$1"
}

# Keys (names only, never values) and the dataset.
preflight() {
  [ -x "$PY" ] || die "missing .venv; run ./setup.sh --label"
  [ -f .env ] || die "create .env in the repo root with ANTHROPIC_API_KEY=... and OPENAI_API_KEY=..."
  for key in ANTHROPIC_API_KEY OPENAI_API_KEY; do
    grep -q "^$key=." .env || die "$key is missing or empty in .env"
  done
  if [ ! -s dataset/questions.jsonl ] || [ ! -s dataset/gold.jsonl ]; then
    die "dataset/questions.jsonl or dataset/gold.jsonl is missing; run git pull"
  fi
}

# Keep the Mac awake for the whole run (macOS only; harmless elsewhere). Call with "$0" "$@", after
# the cd into the repo, so the script is restarted by its own name.
stay_awake() {
  if [ -z "${IMR_AWAKE:-}" ] && command -v caffeinate >/dev/null 2>&1; then
    export IMR_AWAKE=1
    script=$(basename "$1")
    shift
    exec caffeinate -i /bin/sh "./$script" "$@"
  fi
}
