# Progress

**State (2026-11-28):** Dataset v2 code done (24 types, 30,000 real prompts, tracked in `dataset/`);
the source fetch is finishing, then the build is run twice and `dataset/` is pushed. Labelling v2
(agreed types only, credit and rejection handling, `./finish_labeling.sh`) and training
(`./setup.sh`, `./start_training.sh` with memory-based defaults, test evaluation, `predict`) and the
upload (`./publish_model.sh`) are done and tested. The owner runs all three: `docs/RUNBOOK.md`.
The agent runs none of them. The router library is paused.

## Steps
- [x] Step 0. Check in (Gate 0 answered in chat)
- [ ] Step 1. Build the dataset (v2 code done; final build after the fetch)
- [ ] Step 2. Label with two judges (code done; owner runs `./start_labeling.sh`)
- [ ] Step 3. Train and evaluate (code done; owner runs `./start_training.sh`)
- [ ] Step 4. Publish to Hugging Face (code done; owner runs `./publish_model.sh`; ONNX later)
- [ ] Step 5. The Python library (IMR-47 names checked: free)
- [ ] Step 6. Claude Code integration
- [ ] Step 7. The npm library
- [ ] Step 8. CI/CD, docs and wrap-up

## In flight
The Stack Exchange fetch (data/raw/fetch.log). No batches, no training runs.
