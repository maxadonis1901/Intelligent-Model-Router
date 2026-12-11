# Contributing

Thank you for helping. Bug reports, small fixes and docs fixes are welcome as they are; for a new
feature or a change in how prompts are routed, please open an issue first so we can agree on it before
you spend time on code.

## Set up

You need Python 3.12 or newer for the full set of checks (the library itself runs on 3.11).

```sh
git clone https://github.com/sherwinvishesh/Intelligent-Model-Router
cd Intelligent-Model-Router
./setup.sh --dev          # a .venv in the folder with the library, the training code and the test tools
sh scripts/check.sh       # every lint and test suite; it must pass before a pull request
```

Nothing is installed outside the folder. `check.sh` also parses the shared JSON files with Node; any
recent Node will do.

## Work on the library

The library is in `python/`. The quick loop:

```sh
cd python
IMR_SKIP_MODEL_TESTS=1 ../.venv/bin/python -m pytest -q     # every test that needs no model download
../.venv/bin/python -m ruff check . && ../.venv/bin/python -m ruff format .
```

- **No model needed.** `IMR_ENGINE=fake` replaces the scoring model with a stand-in that guesses from
  length and a few keywords, so you can try any command (`IMR_ENGINE=fake .venv/bin/imr route "…"`)
  without the 840 MB download. Its answers are not the model's; the tests use it to check routing.
- **Keep your own settings out of it.** `IMR_CONFIG_HOME` and `IMR_STATE_HOME` point imr at other
  folders; the tests set them for you.
- **The real model.** Tests that need it run when it is downloaded (`imr download`) and are skipped
  with `IMR_SKIP_MODEL_TESTS=1`. They check 200 saved vectors, so a change that moves a score shows.
- **The settings page.** Its browser tests need `pip install -e "python[browser]"` and
  `playwright install chromium`, and are skipped without them.

## Rules the code keeps

- **No paid calls, ever, in a test.** The proxies are tested against fake APIs on 127.0.0.1. A test that
  would reach a real API is a bug.
- **No secrets in commits or logs.** Keys live in `.env` (ignored by git) or the environment. The
  proxies pass a key through and never store or log it; keep it that way.
- **Prompts stay private.** The decision log records scores and reasons; prompt text only when the
  person turns that on.
- **Plain error messages.** Each one says what happened and what to do next, in words a person who has
  never read the code understands.
- **Few dependencies.** A new one needs a reason in the pull request.

## Docs

The reference parts of `docs/CLI.md`, `docs/CONFIG.md` and `docs/TYPES.md`, and all of
`python/README.md`, are written from the code by `scripts/gen_docs.py`. After you change a command's
help, a setting, a profile, the model list, the types or `README.md`:

```sh
.venv/bin/python scripts/gen_docs.py
```

A test fails when they are out of date, and another when a link in the docs leads nowhere.

The website's docs pages, `website/docs/`, are built from `docs/*.md`. After you change a doc:

```sh
.venv/bin/python scripts/gen_site_docs.py
```

`sh scripts/check.sh` and CI fail when the pages are out of date.

## Pull requests

- One change per pull request, with tests that fail without it.
- Say what changes for the person using imr, if anything, and update the docs that describe it.
- `sh scripts/check.sh` passes.

## The model and the dataset

How the scoring model was built, and how to label and train again, is in `docs/RUNBOOK.md` and the
reports beside it. Labelling calls paid APIs and training takes hours on a GPU, so open an issue
before starting on either.
