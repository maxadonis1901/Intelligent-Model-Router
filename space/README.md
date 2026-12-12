---
title: Intelligent Model Router
emoji: 🧭
colorFrom: indigo
colorTo: purple
sdk: gradio
sdk_version: 6.33.0
python_version: "3.12"
app_file: app.py
license: apache-2.0
short_description: See which Claude model a prompt needs, and why
models:
  - sherwinvishesh/intelligent-model-router-engine
datasets:
  - sherwinvishesh/intelligent-model-router-dataset
---

# Intelligent Model Router

Type a prompt you would give a coding assistant. IMR-MODEL reads it and says what kind of work it is and how
hard it is, and the router picks the Claude model it needs: Haiku for easy asks, Sonnet and Opus for most
work, Fable for the hardest. The page shows the answer on all four profiles.

It runs on CPU in this Space. Nothing is sent to any other service and prompts are not saved.

To route your own Claude Code sessions: `pip install intelligent-model-router`, then `imr setup`.

- Code: https://github.com/sherwinvishesh/Intelligent-Model-Router
- Website and docs: https://sherwinvishesh.github.io/Intelligent-Model-Router/
- The model: https://huggingface.co/sherwinvishesh/intelligent-model-router-engine
- The dataset: https://huggingface.co/datasets/sherwinvishesh/intelligent-model-router-dataset
