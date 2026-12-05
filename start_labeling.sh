#!/bin/sh
# Label every prompt with both judges (Claude and OpenAI) through their batch APIs.
#
#   ./start_labeling.sh           smoke test (115 prompts), cost estimate, then the full run
#   ./start_labeling.sh status    what is labelled, in flight, failed, and the spend so far
#   ./start_labeling.sh -y        same as the first, without the questions (you approve up front)
#
# It asks before every step that spends money, and never spends past LABEL_BUDGET_USD (default 80).
# Safe to stop with Ctrl-C and to rerun at any time: it picks up from the run folder
# (artifacts/labels/<judge prompt version>/) and never submits a prompt twice. Batches can take
# hours; leave it running or rerun it later.
# The judge prompt is the one locked in project.json after ./start_bakeoff.sh; until then it refuses.
# Keys are read from .env (ANTHROPIC_API_KEY, OPENAI_API_KEY) and never printed.
set -eu
cd "$(dirname "$0")"

PY=.venv/bin/python
LABEL="$PY -m imr_training.labelling"
YES=0
die() { echo "start_labeling: $*" >&2; exit 1; }
ask() {
  [ "$YES" -eq 1 ] && return 0
  printf '%s [y/N] ' "$1"
  read -r reply
  case "$reply" in y | Y | yes | YES) return 0 ;; *) echo "Stopped. Nothing more was sent."; exit 0 ;; esac
}

case "${1:-}" in
  status) exec $LABEL status ;;
  -y | --yes) YES=1 ;;
  "") ;;
  *) die "unknown argument '$1' (use: status, -y)" ;;
esac

# 1. Preflight: environment, keys (names only), dataset.
[ -x "$PY" ] || die "missing .venv; create it: python3.12 -m venv .venv && .venv/bin/pip install -e 'training[dev]'"
[ -f .env ] || die "create .env in the repo root with ANTHROPIC_API_KEY=... and OPENAI_API_KEY=..."
for key in ANTHROPIC_API_KEY OPENAI_API_KEY; do
  grep -q "^$key=." .env || die "$key is missing or empty in .env"
done
if [ ! -s dataset/questions.jsonl ] || [ ! -s dataset/gold.jsonl ]; then
  die "dataset/questions.jsonl or dataset/gold.jsonl is missing; run git pull"
fi
# The run folder of the judge prompt locked in project.json. Nothing is locked before the bake-off.
ROOT=$($LABEL root) || die "no judge prompt is locked yet. Run ./start_bakeoff.sh first; the winner is then locked in project.json."
SMOKE="$ROOT/smoke/report.json"
echo "==> Judge prompt $(basename "$ROOT"); run folder $ROOT"
# Keep the Mac awake while batches run (macOS only; harmless elsewhere).
AWAKE=""
command -v caffeinate >/dev/null 2>&1 && AWAKE="caffeinate -i"

# 2. Smoke test: 115 prompts (one per type and level) through the normal API, both judges.
if [ ! -s "$SMOKE" ]; then
  echo "==> Smoke test: 115 prompts per judge with the normal API (about a dollar)"
  ask "Run the smoke test now?"
  $LABEL smoke --yes >/dev/null
  echo "    Report saved: $SMOKE"
else
  echo "==> Smoke test already done ($SMOKE)"
fi
$PY - "$SMOKE" <<'EOF2'
import json, sys
r = json.load(open(sys.argv[1]))
print(f"    type agreement {r['type_agreement_percent']}%, complexity rank correlation {r['spearman']}")
for name, d in r["distribution"].items():
    bands = "  ".join(f"{b} {n}" for b, n in d["bands"].items())
    print(f"    {name:7} {bands}   other {r['other_percent'][name]}%")
for name, c in r.get("caching", {}).items():
    hidden = c["reasoning_tokens_mean"]
    extra = f", hidden reasoning {hidden} tokens per reply" if hidden is not None else ""
    print(f"    {name:7} {c['replies_reading_cache']}/{c['replies']} replies read the cached system prompt{extra}")
for w in r["spread_warnings"] + r.get("cache_warnings", []):
    print(f"    WARNING {w}")
EOF2
if $PY -c "import json,sys; sys.exit(1 if json.load(open(sys.argv[1]))['spread_warnings'] else 0)" "$SMOKE"; then :; else
  echo "    The raw scores bunch up more than in the bake-off (docs/BAKEOFF-REPORT.md). You can stop here"
  echo "    and ask before spending more; nothing has been sent beyond the smoke test."
fi

# 3. Estimate from real token counts, then the full run.
echo "==> Estimating the full run at batch prices"
$LABEL estimate >/dev/null
$PY - "$ROOT/estimate.json" <<'EOF'
import json, sys
e = json.load(open(sys.argv[1]))
for name, j in e["per_judge"].items():
    cap = f"  (account cap ${j['cap_usd']:.0f})" if "cap_usd" in j else ""
    print(f"    {name:7} {j['model']:22} {j['prompts']:6} prompts in {j['batches']} batches  ${j['usd_batch']:.2f}{cap}")
    print(f"            system prompt {j['system_prompt_tokens']} tokens, {j['system_prompt_cost']}")
print(f"    to send now ${e['total_usd_batch']:.2f}; spent so far ${e['spent_usd']:.2f}; cap ${e['cap_usd']:.0f}")
over = [n for n, j in e["per_judge"].items() if not j.get("fits_cap", True)]
if over:
    raise SystemExit(f"    This would pass the account cap of {', '.join(over)} (OPENAI_BUDGET_USD / ANTHROPIC_BUDGET_USD)."
                     " Nothing was sent. Top up that account and raise the cap in .env only if you mean to.")
if not e["fits_cap"]:
    raise SystemExit("    This would pass the spend cap. Nothing was sent. Raise LABEL_BUDGET_USD in .env only if you mean to.")
EOF
ask "Start (or continue) the full labelling run?"
echo "==> Labelling. Checks every 5 minutes; Ctrl-C is safe, rerun to continue."
$AWAKE $LABEL run --yes

echo "==> Done. Next: ./finish_labeling.sh (averages, settles types, writes the report, pushes)"
