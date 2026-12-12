#!/bin/sh
# Upload the demo in space/ to Hugging Face as a public Space: <your-hf-name>/intelligent-model-router.
#
#   ./publish_space.sh            lists the files, asks once, uploads
#   ./publish_space.sh --dry-run  lists the files, uploads nothing
#
# Needs HF_TOKEN=... (a write token from https://huggingface.co/settings/tokens) in .env.
set -eu
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || { echo "publish_space: missing .venv; run ./setup.sh first" >&2; exit 1; }
exec .venv/bin/python -m imr_training.publish_space "$@"
