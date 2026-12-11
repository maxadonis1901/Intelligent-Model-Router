"""Upload a trained model to Hugging Face, with a model card built from the training and test reports.

    python -m imr_training.publish               # artifacts/model/run-1/final, asks before uploading
    python -m imr_training.publish --dry-run     # writes the card, lists the files, uploads nothing
    python -m imr_training.publish --run run-2 --public

Needs HF_TOKEN (a write token) in .env. The token is read, never printed.
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import sys
from collections.abc import Callable
from pathlib import Path

from imr_training.shared import REPO_ROOT, load_env, project, type_descriptions

MODELS = REPO_ROOT / "artifacts" / "model"
EVAL = REPO_ROOT / "artifacts" / "eval"
REPORT = REPO_ROOT / "docs" / "MODEL-REPORT.md"
REQUIRED = ("model.safetensors", "rl_agent_config.json", "questions.json", "output_map.json")
BANNER = REPO_ROOT / "docs" / "assets" / "banner.svg"
# What --card-only sends: the card and the banner it shows. Never the weights.
CARD_FILES = ("README.md", "assets/banner.svg")
AUTHOR = ("Sherwin Vishesh Jathanna", "https://github.com/sherwinvishesh")


def _read(path: Path) -> dict | None:
    return json.loads(path.read_text()) if path.exists() else None


def _f(x) -> str:
    return "n/a" if x is None else f"{x:.3f}"


def verdicts(report: str | None) -> list[str]:
    """The bold verdict lines at the top of docs/MODEL-REPORT.md (spread, real difficulty)."""
    return [line for line in (report or "").splitlines() if line.startswith("**")]


def section(report: str | None, title: str) -> list[str]:
    """The body of one `## title` section of the model report, without its heading."""
    body, inside = [], False
    for line in (report or "").splitlines():
        if line.startswith("## "):
            inside = line == f"## {title}"
        elif inside:
            body.append(line)
    return "\n".join(body).strip().splitlines()


def routing(report: str | None) -> list[str]:
    """The routing paragraph and table from the report's real-difficulty section."""
    body = section(report, "5. Real difficulty")
    start = next((i for i, line in enumerate(body) if line.startswith("Routing:")), len(body))
    return [line.replace("laya", "this model") for line in body[start:]]


def judges_agree(report: str | None) -> str | None:
    for line in (report or "").splitlines():
        if line.startswith("| judge A against judge B |"):
            return line.split("|")[2].strip()
    return None


def _best(found: dict, key: str) -> tuple[str, dict] | None:
    scored = [(name, m) for name, m in found.items() if m.get(key) is not None]
    return max(scored, key=lambda nm: nm[1][key]) if scored else None


def glance(model_eval: dict, baselines: dict | None, report: str | None) -> list[str]:
    """The headline numbers next to the best simple model for each."""
    c, t = model_eval["complexity"], model_eval["type"]
    bc = _best((baselines or {}).get("complexity", {}), "spearman")
    bt = _best((baselines or {}).get("type", {}), "accuracy")
    rows = [
        "| | this model | best simple baseline |",
        "|---|---:|---:|",
        f"| complexity order (rank correlation with the labels) | **{_f(c['spearman'])}** |"
        + (f" {_f(bc[1]['spearman'])} ({bc[0]}) |" if bc else " |"),
        f"| complexity mean error (0 to 1) | **{_f(c['mae'])}** |"
        + (f" {_f(bc[1]['mae'])} |" if bc else " |"),
        f"| type accuracy (24 types) | **{t['accuracy']:.1%}** |"
        + (f" {bt[1]['accuracy']:.1%} ({bt[0]}) |" if bt else " |"),
    ]
    lines = [f"On {model_eval['n']:,} held-out test prompts:", "", *rows, ""]
    agree = judges_agree(report)
    if agree:
        lines += [
            f"The two judges that wrote the labels agree with each other at {agree}; the model, at"
            f" {_f(c['spearman'])}, follows their combined order about as closely as one judge follows the"
            " other.",
            "",
        ]
    return lines


WEBSITE = "https://sherwinvishesh.github.io/Intelligent-Model-Router/"
DOCS = WEBSITE + "docs/"
# The built-in profiles: share of a balanced mix per model, easiest first, and the cost against sending
# every prompt to Opus. Checked against the library's own figures by test_publish.py.
PROFILES = (
    ("balanced", "the default", "Haiku 20%, Sonnet 40%, Opus 30%, Fable 10%", "71%"),
    ("save-money", "", "Haiku 40%, Sonnet 45%, Opus 15%", "38.5%"),
    ("max-savings", "", "Haiku 60%, Sonnet 35%, Opus 5%", "24%"),
    ("best-quality", "", "Sonnet 20%, Opus 40%, Fable 40%", "131%"),
)
# What each file in the model repository is for.
REPO_FILES = (
    ("model.safetensors", "the fine-tuned weights"),
    ("rl_agent_config.json", "laya's settings for the model, with its calibration"),
    ("tokenizer/", "the tokenizer"),
    ("questions.json", "the two questions the model answers: type and complexity"),
    ("output_map.json", "spreads the complexity evenly from 0 to 1; always apply it"),
    ("truncation.json", "how long prompts were cut in training: keep the start and the end"),
    ("MODEL-REPORT.md", "every check on the test split, with charts"),
)
# The website's model colours: Haiku, Sonnet, Opus, Fable.
HEAT = ("93F1F7", "9AE187", "FBB65C", "B9C8FF")


def _badge(label: str, value: str, color: str) -> str:
    def esc(text: str) -> str:
        return text.replace("-", "--").replace("_", "__").replace(" ", "%20").replace("+", "%2B")

    url = f"https://img.shields.io/badge/{esc(label)}-{esc(value)}-{color}?style=flat-square"
    # Hugging Face shows a card's images as blocks; this keeps the badges in one row.
    return f'<img src="{url}" alt="{label}: {value}" style="display: inline-block; vertical-align: middle;">'


def header(repo_id: str, cfg: dict, dataset: str, n_types: int) -> list[str]:
    """The centered top of the card: banner, name, one-line pitch, badges and links."""
    pypi = f"https://pypi.org/project/{cfg['names']['pypi_package']}/"
    banner = f"https://huggingface.co/{repo_id}/resolve/main/{CARD_FILES[1]}"
    return [
        '<p align="center">',
        f'  <img src="{banner}" width="100%" alt="Prompts pour through IMR-MODEL on your machine and out to'
        ' Haiku, Sonnet, Opus or Fable">',
        "</p>",
        "",
        '<h1 align="center">IMR-MODEL</h1>',
        "",
        '<p align="center">',
        "  <b>The scoring model behind Intelligent Model Router (imr).</b><br>",
        "  What kind of work is this prompt, and how hard is it?",
        f"  One pass gives its type ({n_types} types) and a complexity from 0 to 1, spread evenly,"
        " so a harness can send each prompt to the model it needs.",
        "</p>",
        "",
        '<p align="center">',
        "  " + _badge("license", "Apache-2.0", HEAT[0]),
        "  " + _badge("base", "ModernBERT-large", HEAT[1]),
        "  " + _badge("types", str(n_types), HEAT[2]),
        "  " + _badge("runs", "on your machine", HEAT[3]),
        "</p>",
        "",
        '<p align="center">',
        f'  <a href="{cfg["github_remote"]}"><b>Code</b></a> ·',
        f'  <a href="{dataset}">Dataset and labels</a> ·',
        f'  <a href="{WEBSITE}">Website</a> ·',
        f'  <a href="{DOCS}">Docs</a> ·',
        f'  <a href="{pypi}">imr on PyPI</a>',
        "</p>",
        "",
    ]


def hero(model_eval: dict, report: str | None, n_types: int) -> list[str]:
    """Four headline figures in a row, from the test results."""
    c, t = model_eval["complexity"], model_eval["type"]
    agree = judges_agree(report)
    order = "complexity order against the judges' labels" + (
        f"; the two judges agree with each other at {agree}" if agree else ""
    )
    cells = [
        (_f(c["spearman"]), order),
        (f"{t['accuracy']:.1%}", f"type right, of {n_types} types"),
        ("0 to 1", "complexity spread evenly: 0.8 is harder than 80% of a balanced mix"),
        ("Local", "runs on CPU or GPU; prompts never leave the machine to be scored"),
    ]
    row = [
        f'    <td align="center" width="25%"><h3>{big}</h3><sub>{small}</sub></td>' for big, small in cells
    ]
    return ["<table>", "  <tr>", *row, "  </tr>", "</table>", ""]


def card(
    repo_id: str,
    run_dir: Path,
    model_eval: dict | None,
    baselines: dict | None,
    report: str | None = None,
) -> str:
    cfg = project()
    owner = repo_id.split("/")[0]
    dataset = f"https://huggingface.co/datasets/{owner}/{cfg['names']['hf_dataset_repo']}"
    train = _read(run_dir / "train_report.json") or {}
    types = type_descriptions()
    bands = cfg["complexity_bands"]
    lo = 0.0
    lines = [
        "---",
        "license: apache-2.0",
        "library_name: laya",
        "pipeline_tag: text-classification",
        f"base_model: {cfg['model']['base']}",
        "language: [en]",
        "tags: [router, llm-routing, prompt-classification, complexity, modernbert]",
        "---",
        "",
        *header(repo_id, cfg, dataset, len(types)),
    ]
    if model_eval:
        lines += hero(model_eval, report, len(types))
    lines += [
        "## What it does",
        "",
        "Give it a prompt meant for an AI model. It returns the prompt's **type** and **complexity**,"
        " and a harness uses them to pick a model that fits: a cheap one for a typo, the strongest for"
        " a hard design question. Fine-tuned from"
        f" [{cfg['model']['base']}](https://huggingface.co/{cfg['model']['base']})"
        " (ModernBERT-large, 512 tokens).",
        "",
        "It is small enough to run next to your editor: it scores a prompt in under a tenth of a second on"
        " a recent Mac GPU once loaded, and the prompt is never sent anywhere to be scored.",
        "",
    ]
    if model_eval:
        lines += ["## At a glance", "", *glance(model_eval, baselines, report)]
    lines += [
        "## What routing saves",
        "",
        "In imr, a profile says which share of prompts each Claude model gets, easiest first. The cost is"
        " for a balanced mix of prompts at list prices, against sending every prompt to Opus.",
        "",
        "| profile | where prompts go | cost against all Opus |",
        "|---|---|---:|",
        *(
            f"| `{name}`{f' ({note})' if note else ''} | {spread} | {cost} |"
            for name, note, spread, cost in PROFILES
        ),
        "",
        "The default spends 29% less than all-Opus and still gives the hardest tenth of prompts to Fable."
        f" The lines can be moved anywhere: see [Settings]({DOCS}CONFIG.html).",
        "",
    ]
    lines += [
        "## Use",
        "",
        "### With imr: route every prompt",
        "",
        "[imr](https://pypi.org/project/intelligent-model-router/) runs this model on your machine and"
        " sends each prompt to Haiku, Sonnet, Opus or Fable. It works with Claude Code, with tools that"
        " speak the OpenAI API, with command-line tools and from Python.",
        "",
        "```sh",
        "pip install intelligent-model-router",
        "imr setup && imr claude",
        "```",
        "",
        "```python",
        "from intelligent_model_router import Router",
        "",
        'route = Router().route("add a retry to the uploader")',
        "print(route.model, route.score, route.type)",
        "```",
        "",
        "### On its own, with laya",
        "",
        "```",
        "pip install laya==0.5.4 huggingface_hub numpy",
        "```",
        "",
        "```python",
        "import json, laya, numpy as np",
        "from huggingface_hub import snapshot_download",
        "",
        f'path = snapshot_download("{repo_id}")',
        "agent = laya.load(path)",
        'questions = json.load(open(f"{path}/questions.json"))',
        'stretch = json.load(open(f"{path}/output_map.json"))',
        'out = agent.predict("Fix the race condition in this Go worker pool", questions)',
        'kind = out["answers"]["type"]["choice"]',
        'kind_confidence = out["answers"]["type"]["answer_confidence"]  # calibrated',
        f'raw = out["answers"]["complexity"]["score"] / {cfg["model"]["score_levels"] - 1}',
        'complexity = float(np.interp(raw, stretch["raw"], stretch["flat"]))  # 0 to 1, evenly spread',
        "```",
        "",
        "Always apply `output_map.json`: it spreads the complexity evenly over a balanced mix of prompts"
        " (a fifth in each band) without changing which prompt is harder. A score of 0.8 means harder"
        " than about 80% of that mix.",
        "",
        "Prompts longer than the model's window are best cut keeping the start and the end"
        " (see `truncation.json` and `imr_training/model/truncate.py`), as in training.",
        "",
        "### Files",
        "",
        "| file | what it is |",
        "|---|---|",
        *(f"| `{name}` | {what} |" for name, what in REPO_FILES),
        "",
    ]
    examples = section(report, "6. Twenty prompts to read")
    if examples:
        lines += ["## Example scores", "", *examples, ""]
    lines += ["## Complexity bands", "", "| band | complexity |", "|---|---|"]
    for b in bands:
        lines.append(f"| {b['name']} | {lo:.1f} to {b['upto']:.1f} |")
        lo = b["upto"]
    lines += [
        "",
        "## Types",
        "",
        "<details>",
        f"<summary>The {len(types)} types</summary>",
        "",
        "| type | meaning |",
        "|---|---|",
    ]
    lines += [f"| `{name}` | {desc} |" for name, desc in types.items()]
    lines += [
        "",
        "</details>",
        "",
        "## Training data",
        "",
        "<details>",
        "<summary>33,000 prompts, each labelled by two judge models</summary>",
        "",
        f"33,000 real prompts from public datasets, each with its licence and credit ({dataset})."
        " Two LLM judges (one Claude, one OpenAI model) rated each prompt independently. Their scores"
        " are used only to put the prompts in order: a prompt's complexity is its place in the combined"
        " order of both judges, so on the balanced part of the data a fifth of the prompts sits in each"
        " band. Where the judges gave different types, the prompt teaches complexity only.",
        "",
    ]
    if all(isinstance(train.get(k), int) for k in ("train_items", "validation_items", "updates")):
        lines += [
            f"Training rows: {train['train_items']:,}; validation rows: {train['validation_items']:,};"
            f" optimizer updates: {train['updates']:,}.",
            "",
        ]
    lines += ["</details>", "", "## Results on the test split", ""]
    for line in verdicts(report):
        lines += [line, ""]
    if model_eval:
        c, t = model_eval["complexity"], model_eval["type"]
        typed = t.get("n")
        lines += [
            f"{model_eval['n']:,} held-out test prompts"
            + (f"; type on the {typed:,} whose judges gave the same one." if typed else "."),
            "",
            "| model | complexity spearman | complexity MAE | band accuracy | type accuracy | type F1 |",
            "|---|---:|---:|---:|---:|---:|",
            f"| this model | {_f(c['spearman'])} | {_f(c['mae'])} | {_f(c['band_accuracy'])}"
            f" | {_f(t['accuracy'])} | {_f(t['macro_f1'])} |",
        ]
        for name, m in (baselines or {}).get("complexity", {}).items():
            lines.append(
                f"| baseline {name} | {_f(m['spearman'])} | {_f(m['mae'])} | {_f(m['band_accuracy'])} | | |"
            )
        for name, m in (baselines or {}).get("type", {}).items():
            lines.append(f"| baseline {name} | | | | {_f(m['accuracy'])} | {_f(m['macro_f1'])} |")
    else:
        lines.append("Not measured yet (run `python -m imr_training.eval.model`).")
    if routing(report):
        lines += ["", "### Routing on real outcomes", "", *routing(report)]
    if report:
        lines += [
            "",
            "Every check, with charts: `MODEL-REPORT.md` in this repository, also on the"
            f" [website]({DOCS}MODEL-REPORT.html).",
        ]
    lines += [
        "",
        "## Limits",
        "",
        "- English prompts; other languages were rare in training.",
        "- Labels come from LLM judges, not people: the model learns their view of how demanding a prompt"
        " looks. A short question that is secretly hard, like a one-line exam question most models miss,"
        " can score low. Send prompts near a threshold up a tier.",
        "- Complexity is relative: it ranks a prompt against a balanced mix, it is not a chance of failure.",
        "- Only the first and last part of a very long prompt is read.",
        "",
        "## Learn more",
        "",
        f"- [The docs]({DOCS}): setup for Claude Code and other tools, every command and setting.",
        f"- [How the labels were made]({DOCS}LABELLING.html) and"
        f" [the label report]({DOCS}LABEL-REPORT.html).",
        f"- [Train it yourself]({DOCS}RUNBOOK.html), from the dataset to this repository.",
        f"- [The code]({cfg['github_remote']}), Apache-2.0. Issues and pull requests are welcome.",
        "",
        "## Citation",
        "",
        "```bibtex",
        "@software{imr_model_2026,",
        f"  author = {{{AUTHOR[0]}}},",
        "  title = {IMR-MODEL: prompt type and complexity for routing between language models},",
        "  year = {2026},",
        f"  url = {{https://huggingface.co/{repo_id}}}",
        "}",
        "```",
        "",
        *footer(),
    ]
    return "\n".join(lines)


def footer() -> list[str]:
    name, url = AUTHOR
    return [
        '<div align="center">',
        "<br>",
        "",
        f"Made with ❤️ by **[{name}]({url})**",
        "",
        f"Copyright © 2026 {name}",
        "",
        "</div>",
        "",
    ]


def files(folder: Path) -> list[tuple[str, int]]:
    return sorted((str(p.relative_to(folder)), p.stat().st_size) for p in folder.rglob("*") if p.is_file())


def _size(n: int) -> str:
    x = float(n)
    for unit in ("B", "KB", "MB"):
        if x < 1024:
            return f"{n} B" if unit == "B" else f"{x:.1f} {unit}"
        x /= 1024
    return f"{x:.1f} GB"


def token_from_env() -> str | None:
    load_env()
    return os.environ.get("HF_TOKEN") or None


def publish(
    run: str = "run-1",
    repo: str | None = None,
    private: bool | None = None,
    dry_run: bool = False,
    api=None,
    token: str | None = None,
    ask: Callable[[str], str] = input,
    out=sys.stdout,
    models: Path = MODELS,
    eval_dir: Path = EVAL,
    report: Path = REPORT,
    card_only: bool = False,
    banner: Path = BANNER,
) -> dict:
    run_dir = models / run
    final = run_dir / "final"
    missing = [f for f in REQUIRED if not (final / f).exists()]
    if card_only:
        final.mkdir(parents=True, exist_ok=True)
    elif missing:
        raise SystemExit(
            f"{final} is not a finished model (missing {', '.join(missing)}); run ./start_training.sh"
        )
    name = project()["names"]["hf_model_repo"]
    if dry_run:
        repo_id = repo or f"<your-hf-name>/{name}"
    else:
        token = token or token_from_env()
        if not token:
            raise SystemExit(
                "HF_TOKEN is not set. Create a write token at https://huggingface.co/settings/tokens"
                " and add the line HF_TOKEN=... to .env (never commit it)."
            )
        if api is None:
            from huggingface_hub import HfApi

            api = HfApi()
        repo_id = repo or f"{api.whoami(token=token)['name']}/{name}"
    model_eval = _read(eval_dir / "model.json")
    text = None
    if report.exists():
        shutil.copyfile(report, final / "MODEL-REPORT.md")
        text = report.read_text()
    (final / "README.md").write_text(
        card(repo_id, run_dir, model_eval, _read(eval_dir / "baselines.json"), text)
    )
    if banner.exists():
        (final / CARD_FILES[1]).parent.mkdir(exist_ok=True)
        shutil.copyfile(banner, final / CARD_FILES[1])
    if card_only:
        return _card_only(api, token, repo_id, final, dry_run, ask, out)
    listing = files(final)
    total = sum(s for _, s in listing)
    print(f"Model folder: {final}", file=out)
    for path, size in listing:
        print(f"  {path:40} {_size(size):>10}", file=out)
    print(f"  {'total':40} {_size(total):>10}", file=out)
    if model_eval is None:
        print("Note: no test results yet (artifacts/eval/model.json); the card says so.", file=out)
    if dry_run:
        print(f"Dry run: nothing uploaded. The model card is {final / 'README.md'}", file=out)
        return {"uploaded": False, "repo": repo_id, "files": len(listing)}
    if private is None:
        answer = (
            ask("Make the Hugging Face repo private or public? [private/public] (private) ").strip().lower()
        )
        if answer not in ("", "private", "public"):
            raise SystemExit("answer private or public")
        private = answer != "public"
    vis = "private" if private else "public"
    url = f"https://huggingface.co/{repo_id}"
    if (
        ask(f"Upload {len(listing)} files ({_size(total)}) to {url} as {vis}? Type yes: ").strip().lower()
        != "yes"
    ):
        print("Not uploaded.", file=out)
        return {"uploaded": False, "repo": repo_id, "files": len(listing)}
    assert api is not None
    api.create_repo(repo_id, token=token, private=private, exist_ok=True)
    api.upload_folder(
        repo_id=repo_id,
        folder_path=str(final),
        token=token,
        commit_message=f"Upload {run}",
    )
    print(f"Uploaded: {url}", file=out)
    print("(If the repo already existed, its visibility was left as it was.)", file=out)
    return {"uploaded": True, "repo": repo_id, "files": len(listing), "private": private}


def _card_only(api, token, repo_id: str, final: Path, dry_run: bool, ask, out) -> dict:
    """Replace the card and its banner on Hugging Face and nothing else: no weights, same visibility."""
    url = f"https://huggingface.co/{repo_id}"
    send = [f for f in CARD_FILES if (final / f).exists()]
    if dry_run:
        print(f"Dry run: nothing uploaded. The model card is {final / 'README.md'}", file=out)
        return {"uploaded": False, "repo": repo_id, "files": len(send)}
    if not api.repo_exists(repo_id, token=token):
        raise SystemExit(
            f"{url} is not on Hugging Face yet; run ./publish_model.sh once without --card-only."
        )
    question = f"Replace the model card ({' and '.join(send)} only) at {url}? Type yes: "
    if ask(question).strip().lower() != "yes":
        print("Not uploaded.", file=out)
        return {"uploaded": False, "repo": repo_id, "files": len(send)}
    api.upload_folder(
        repo_id=repo_id,
        folder_path=str(final),
        allow_patterns=send,
        token=token,
        commit_message="Update the model card",
    )
    print(f"Model card updated: {url}. Nothing else was uploaded; visibility unchanged.", file=out)
    return {"uploaded": True, "repo": repo_id, "files": len(send)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", default=os.environ.get("IMR_RUN", "run-1"), help="folder under artifacts/model/")
    ap.add_argument("--repo", help="override <your-hf-name>/intelligent-model-router-engine")
    vis = ap.add_mutually_exclusive_group()
    vis.add_argument("--private", dest="private", action="store_true", default=None)
    vis.add_argument("--public", dest="private", action="store_false")
    ap.add_argument("--dry-run", action="store_true", help="show the card and files, upload nothing")
    ap.add_argument(
        "--card-only",
        action="store_true",
        help="rebuild the model card and upload README.md and its banner only, never the weights",
    )
    args = ap.parse_args(argv)
    publish(args.run, args.repo, args.private, args.dry_run, card_only=args.card_only)
    return 0


if __name__ == "__main__":
    sys.exit(main())
