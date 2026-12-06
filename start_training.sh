#!/bin/sh
# Train the router model on the finished labels (dataset/labels.jsonl, written by ./finalize_labeling.sh).
#
#   ./start_training.sh check   first, on the machine that will train: a 10-minute run that stops,
#                               resumes, saves, loads and scores the model, and measures the speed
#   ./start_training.sh         baselines, Laya training data, fine-tune (resumes if stopped), test results,
#                               then docs/MODEL-REPORT.md (spread PASS or FAIL first) and an offer to push it
#
# The long run refuses to start until the check has passed on this machine with these settings.
# Every answered row teaches complexity; rows where both judges gave the same type teach the type too.
# After each epoch the validation split is scored; the best epoch becomes the final model.
#
# Settings (environment variables, all optional):
#   IMR_RUN=run-1          output folder name under artifacts/model/
#   IMR_EPOCHS=3           passes over the training split
#   IMR_MICRO_BATCH        prompts per step     (default from memory: 8 at 48 GB or more, else 4)
#   IMR_GRAD_ACCUM         steps per update     (default: 8 at 48 GB or more, else 16)
#                          an update is 64 prompt-question pairs: about 32 prompts, since most ask two
#   IMR_CHECKPOINTING=1    recompute activations to save memory (default: off at 48 GB or more)
#
# Safe to stop with Ctrl-C and to rerun: training saves its full state every 100 updates and at
# each epoch end, and continues from there. Changing the settings above needs a new IMR_RUN.
# If the Mac runs out of memory: IMR_RUN=run-2 IMR_MICRO_BATCH=4 IMR_GRAD_ACCUM=16 IMR_CHECKPOINTING=1
set -eu
cd "$(dirname "$0")"

PY=.venv/bin/python
RUN="${IMR_RUN:-run-1}"
MODE="${1:-train}"
case "$MODE" in check|train) ;; *) echo "usage: ./start_training.sh [check]" >&2; exit 2 ;; esac
LABELS=dataset/labels.jsonl
die() { echo "start_training: $*" >&2; exit 1; }

# 1. Preflight.
[ -x "$PY" ] || die "missing .venv; run ./setup.sh first"
[ -s dataset/questions.jsonl ] || die "dataset/questions.jsonl is missing; git pull"
[ -s "$LABELS" ] || die "no $LABELS yet; run ./finalize_labeling.sh on the labelling laptop (it pushes), then git pull here"
$PY - "$LABELS" <<'EOF'
import json, sys
from collections import Counter
rows = [json.loads(line) for line in open(sys.argv[1]) if line.strip()]
c = Counter(r["status"] for r in rows)
keep = [r for r in rows if r["status"] == "ok"]
typed = sum(bool(r.get("type_agreed")) for r in keep)
print(f"==> Labels: {dict(c)}; {len(keep):,} rows teach complexity, {typed:,} of them the type too")
if c.get("pending"):
    raise SystemExit("start_training: labelling is not finished; run ./start_labeling.sh, then ./finalize_labeling.sh")
if not keep or any("flat_a" not in r for r in keep):
    raise SystemExit("start_training: these labels were not finalized; run ./finalize_labeling.sh first")
if not typed:
    raise SystemExit("start_training: no row has a type both judges agreed on")
EOF

# 2. Batch settings from the machine's memory (Apple silicon shares it between CPU and GPU).
MEM_GB=0
if command -v sysctl >/dev/null 2>&1; then
  MEM_GB=$(( $(sysctl -n hw.memsize 2>/dev/null || echo 0) / 1073741824 ))
fi
if [ "$MEM_GB" -ge 48 ]; then MB=8; GA=8; CK=0; else MB=4; GA=16; CK=1; fi
MB="${IMR_MICRO_BATCH:-$MB}"; GA="${IMR_GRAD_ACCUM:-$GA}"; CK="${IMR_CHECKPOINTING:-$CK}"
CKFLAG=""
[ "$CK" = "1" ] || CKFLAG="--no-gradient-checkpointing"
CHECKFLAG=""
[ "$CK" = "1" ] && CHECKFLAG="--checkpointing"
echo "==> Memory ${MEM_GB} GB: micro-batch $MB x accumulation $GA, gradient checkpointing $([ "$CK" = 1 ] && echo on || echo off)"

AWAKE=""
command -v caffeinate >/dev/null 2>&1 && AWAKE="caffeinate -i"

if [ "$MODE" = check ]; then
  echo "==> Laya training data"
  $PY -m imr_training.model.laya_data --labels "$LABELS"
  echo "==> The check (about 10 minutes)"
  # shellcheck disable=SC2086
  $AWAKE $PY -m imr_training.model.check --micro-batch "$MB" --grad-accum "$GA" $CHECKFLAG \
    --epochs "${IMR_EPOCHS:-3}" --labels "$LABELS"
  exit 0
fi

# shellcheck disable=SC2086
$PY -m imr_training.model.check --require --micro-batch "$MB" --grad-accum "$GA" $CHECKFLAG

# 3. Baselines first (fast, CPU): the numbers the model has to beat.
echo "==> Baselines"
$PY -m imr_training.eval.baselines --labels "$LABELS"

# 4. Training data in Laya's format (start+end truncation, one-hot type, averaged complexity).
echo "==> Laya training data"
$PY -m imr_training.model.laya_data --labels "$LABELS"

# 5. Fine-tune. Downloads the pinned base model the first time.
echo "==> Fine-tuning into artifacts/model/$RUN (Ctrl-C is safe; rerun to continue)"
# shellcheck disable=SC2086
$AWAKE $PY -m imr_training.model.train --out "artifacts/model/$RUN" \
  --epochs "${IMR_EPOCHS:-3}" --micro-batch "$MB" --grad-accum "$GA" $CKFLAG

# 6. Test split, next to the baselines.
[ -s "artifacts/model/$RUN/final/model.safetensors" ] || die "training stopped before the end; rerun to continue"
echo "==> Test results"
$PY -m imr_training.eval.model --model "artifacts/model/$RUN/final" --labels "$LABELS"

# 7. The model report: spread first, then order, type, groups, real difficulty and twenty prompts.
echo "==> Model report"
$PY -m imr_training.eval.model_report --model "artifacts/model/$RUN/final" --labels "$LABELS"
if [ -t 0 ]; then
  printf "Commit and push docs/MODEL-REPORT.md so it can be read from anywhere? [y/N] "
  read -r ANSWER
  case "$ANSWER" in
    y|Y|yes)
      git add docs/MODEL-REPORT.md
      git commit -m "Model report: $RUN" -- docs/MODEL-REPORT.md
      git push ;;
    *) echo "    Left uncommitted: docs/MODEL-REPORT.md" ;;
  esac
fi

echo "==> Done. Model: artifacts/model/$RUN/final"
echo "    Try it:  $PY -m imr_training.model.predict --model artifacts/model/$RUN/final \"your prompt\""
echo "    Upload:  add HF_TOKEN to .env, then ./publish_model.sh"
