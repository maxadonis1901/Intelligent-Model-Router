#!/bin/sh
# Train the router model on the finished labels.
#
#   ./start_training.sh          baselines, Laya training data, fine-tune (resumes if stopped)
#
# Settings (environment variables, all optional):
#   IMR_RUN=run-1          output folder name under artifacts/model/
#   IMR_EPOCHS=3           passes over the training split
#   IMR_MICRO_BATCH=4      prompts per step; lower it if the Mac runs out of memory
#   IMR_GRAD_ACCUM=16      steps per optimizer update (4 x 16 = 64 prompts per update)
#
# Safe to stop with Ctrl-C and to rerun: training saves its full state every 100 updates and at
# each epoch end, and continues from there. Changing the settings above needs a new IMR_RUN.
# Memory: the base model is large (about 6 GB of training state); close big apps before starting.
set -eu
cd "$(dirname "$0")"

PY=.venv/bin/python
RUN="${IMR_RUN:-run-1}"
die() { echo "start_training: $*" >&2; exit 1; }

# 1. Preflight: every prompt must have a final label.
[ -x "$PY" ] || die "missing .venv; create it: python3.12 -m venv .venv && .venv/bin/pip install -e 'training[dev]'"
[ -s artifacts/labels/labels.jsonl ] || die "no labels yet; run ./start_labeling.sh first"
$PY - <<'EOF'
import json
from collections import Counter
rows = [json.loads(line) for line in open("artifacts/labels/labels.jsonl")]
c = Counter(r["status"] for r in rows)
print(f"==> Labels: {dict(c)}")
if c.get("pending"):
    raise SystemExit("start_training: labelling is not finished; rerun ./start_labeling.sh")
EOF
AWAKE=""
command -v caffeinate >/dev/null 2>&1 && AWAKE="caffeinate -i"

# 2. Baselines first (fast, CPU): the numbers the model has to beat.
echo "==> Baselines"
$PY -m imr_training.eval.baselines

# 3. Training data in Laya's format (start+end truncation, soft targets).
echo "==> Laya training data"
$PY -m imr_training.model.laya_data

# 4. Fine-tune. Downloads the pinned base model the first time.
echo "==> Fine-tuning into artifacts/model/$RUN (Ctrl-C is safe; rerun to continue)"
$AWAKE $PY -m imr_training.model.train --out "artifacts/model/$RUN" \
  --epochs "${IMR_EPOCHS:-3}" --micro-batch "${IMR_MICRO_BATCH:-4}" --grad-accum "${IMR_GRAD_ACCUM:-16}"

echo "==> Done. Model: artifacts/model/$RUN/final  Report: artifacts/model/$RUN/train_report.json"
