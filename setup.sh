#!/bin/sh
# One-time setup on a fresh clone: a project-local Python environment in .venv (nothing global).
#
#   ./setup.sh            training and upload tools (enough for ./start_training.sh, ./publish_model.sh)
#   ./setup.sh --label    also the judge SDKs, for the labelling scripts
#   ./setup.sh --dev      everything, the library and the test tools (sh scripts/check.sh)
set -eu
cd "$(dirname "$0")"

EXTRAS="train"
case "${1:-}" in
  --label) EXTRAS="train,label" ;;
  --dev) EXTRAS="dev,train,label" ;;
  "") ;;
  *) echo "usage: ./setup.sh [--label|--dev]" >&2; exit 2 ;;
esac

PYTHON=""
for p in python3.12 python3.13 python3; do
  if command -v "$p" >/dev/null 2>&1 && "$p" -c 'import sys; sys.exit(sys.version_info < (3, 12))'; then
    PYTHON="$p"; break
  fi
done
[ -n "$PYTHON" ] || { echo "setup: needs Python 3.12 or newer (brew install python@3.12)" >&2; exit 1; }

[ -x .venv/bin/python ] || { echo "==> Creating .venv with $PYTHON"; "$PYTHON" -m venv .venv; }
echo "==> Installing training[$EXTRAS] into .venv"
.venv/bin/python -m pip install --quiet --upgrade pip
.venv/bin/python -m pip install --quiet -e "training[$EXTRAS]"
if [ "${1:-}" = "--dev" ]; then
  echo "==> Installing the library, python[dev], into .venv"
  .venv/bin/python -m pip install --quiet -e "python[dev]"
fi

.venv/bin/python - <<'PY'
import torch
mps = torch.backends.mps.is_available()
cuda = torch.cuda.is_available()
print(f"==> torch {torch.__version__}; Apple GPU (MPS): {'yes' if mps else 'no'}; CUDA: {'yes' if cuda else 'no'}")
if not (mps or cuda):
    print("    No GPU found: training will run on the CPU and take much longer.")
PY
[ -f .env ] || { cp .env.example .env 2>/dev/null && echo "==> Created .env from .env.example (fill in only the keys you need)"; } || true
if [ "${1:-}" = "--dev" ]; then echo "==> Ready. Next: sh scripts/check.sh"; else echo "==> Ready. Next: ./start_training.sh"; fi
