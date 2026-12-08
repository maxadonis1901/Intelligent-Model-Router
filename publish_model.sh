#!/bin/sh
# Upload the trained model to Hugging Face as <your-hf-name>/intelligent-model-router-engine.
#
#   ./publish_model.sh              asks private or public, then asks once more before uploading
#   ./publish_model.sh --dry-run    writes the model card and lists the files, uploads nothing
#   ./publish_model.sh --card-only  rebuilds the model card and uploads README.md and its banner only (no weights)
#   ./publish_model.sh --run run-2 --public
#
# Needs HF_TOKEN=... (a write token from https://huggingface.co/settings/tokens) in .env.
set -eu
cd "$(dirname "$0")"
[ -x .venv/bin/python ] || { echo "publish_model: missing .venv; run ./setup.sh first" >&2; exit 1; }
exec .venv/bin/python -m imr_training.publish "$@"
