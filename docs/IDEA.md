# Intelligent Model Router (IMR)

An open-source router that picks which AI model should answer a prompt.

## What it does

A small local model reads a prompt and returns:

1. **Type**: one of 24 fixed labels (`schema/types.json`): ten for code, six for knowledge and
   reasoning, five for language work, agent tool use, conversation, and `other` for the rare rest.
2. **Complexity**: a number from 0 to 1, meaning how capable a model must be to handle it well.

A library turns those into a model choice using settings the user controls. Simple mode maps
complexity ranges to models (for example 0 to 0.35 Haiku, 0.35 to 0.70 Sonnet, above Opus). Full
mode also lets a type have a fixed model or its own ranges, plus rules and an "unsure" action.

## The pieces

1. **Dataset**: 30,000 real prompts from public sources, spread evenly over 23 types and 5
   difficulty levels (plus 560 short follow-up messages), each labelled for type and complexity by
   two large models through batch APIs. A separate 414-prompt gold set for humans.
2. **Model**: Laya (Apache-2.0, ModernBERT-large base) fine-tuned on those labels, exported to ONNX.
3. **Libraries**: a Python package (the reference) and an npm package with identical behaviour,
   proven by shared test vectors.
4. **Claude Code integration**: a launcher, an MCP server, a skill, per-tier subagents and a plugin.
5. The prompts and labels are in the repo (`dataset/`); the weights go to Hugging Face.

## Design principles

- The model knows nothing about providers; model names live in config.
- Everything is configurable: other projects will import it.
- Every step leaves a clean record for a later paper: seeds, frozen splits, raw judge outputs,
  costs, versions.

## Names

Repo, PyPI and npm: `intelligent-model-router`. Import: `intelligent_model_router`. Command:
`intelligent-model-router` (alias `imr`). HF: `intelligent-model-router-engine` (model),
`intelligent-model-router-dataset` (dataset).

## Out of scope for v1

Savings report, public router benchmark, budget tuning, distilled model, official adapters for other
tools, mid-session model-swapping proxy. Listed in docs/ROADMAP.md.

Full brief: docs/SPEC.md.
