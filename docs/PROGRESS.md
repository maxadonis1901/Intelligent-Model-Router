# Progress

**State (2026-11-25, evening):** Dataset code done; the final 30,000 + 420 build runs as soon as the
last Stack Exchange sites finish downloading (a trial build on the sources so far already gives
exactly 30,000 + 420). Labelling and training code are done and wrapped in two scripts the owner
runs: `./start_labeling.sh` (needs both keys in `.env`) and then `./start_training.sh`. The agent
does not run either. The router library (IMR-48) is paused, with a security fix noted on the ticket.

## Steps
- [x] Step 0. Check in and set up the board (Gate 0 answered in chat; IMR-13 awaits `clara answer`)
- [ ] Step 1. Build the dataset (IMR-20 done, in review)
- [ ] Step 2. Label with two judges
- [ ] Step 3. Train and evaluate
- [ ] Step 4. Export and publish to Hugging Face
- [ ] Step 5. The Python library (IMR-47 names checked: free)
- [ ] Step 6. Claude Code integration
- [ ] Step 7. The npm library
- [ ] Step 8. CI/CD, docs and wrap-up

## In flight
The Stack Exchange fetch (data/raw/fetch.log). No batches, no training runs.
