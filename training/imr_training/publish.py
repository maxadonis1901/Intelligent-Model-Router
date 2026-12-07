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


def _read(path: Path) -> dict | None:
    return json.loads(path.read_text()) if path.exists() else None


def _f(x) -> str:
    return "n/a" if x is None else f"{x:.3f}"


def verdicts(report: str | None) -> list[str]:
    """The bold verdict lines at the top of docs/MODEL-REPORT.md (spread, real difficulty)."""
    return [line for line in (report or "").splitlines() if line.startswith("**")]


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
    bands = cfg["complexity_bands"]
    lo = 0.0
    lines = [
        "---",
        "license: apache-2.0",
        "library_name: laya",
        "pipeline_tag: text-classification",
        f"base_model: {cfg['model']['base']}",
        "language: [en]",
        "tags: [router, prompt-classification, complexity, modernbert]",
        "---",
        "",
        f"# {repo_id.split('/')[-1]}",
        "",
        "Reads a prompt sent to an AI model and returns its **type** (24 types) and its **complexity**"
        " (0 to 1), so a harness can pick a model that fits. Fine-tuned from"
        f" [{cfg['model']['base']}](https://huggingface.co/{cfg['model']['base']})"
        " (ModernBERT-large, 512 tokens).",
        "",
        f"Code: {cfg['github_remote']}. Dataset and labels: {dataset}",
        "",
        "## Use",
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
        "## Types",
        "",
        "| type | meaning |",
        "|---|---|",
    ]
    lines += [f"| `{name}` | {desc} |" for name, desc in type_descriptions().items()]
    lines += ["", "## Complexity bands", "", "| band | complexity |", "|---|---|"]
    for b in bands:
        lines.append(f"| {b['name']} | {lo:.1f} to {b['upto']:.1f} |")
        lo = b["upto"]
    lines += [
        "",
        "## Training data",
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
    lines += ["## Results on the test split", ""]
    if verdicts(report):
        for line in verdicts(report):
            lines += [line, ""]
        lines += ["Full results, with charts: `MODEL-REPORT.md` in this repository.", ""]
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
    lines += [
        "",
        "## Limits",
        "",
        "- English prompts; other languages were rare in training.",
        "- Labels come from LLM judges, not people: the model learns their view of complexity. On exam"
        " questions, its order follows how often models really fail them only weakly (see"
        " `MODEL-REPORT.md`, real difficulty).",
        "- Complexity is relative: it ranks a prompt against a balanced mix, it is not a chance of failure.",
        "- Only the first and last part of a very long prompt is read.",
        "",
    ]
    return "\n".join(lines)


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
) -> dict:
    run_dir = models / run
    final = run_dir / "final"
    missing = [f for f in REQUIRED if not (final / f).exists()]
    if missing:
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


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--run", default=os.environ.get("IMR_RUN", "run-1"), help="folder under artifacts/model/")
    ap.add_argument("--repo", help="override <your-hf-name>/intelligent-model-router-engine")
    vis = ap.add_mutually_exclusive_group()
    vis.add_argument("--private", dest="private", action="store_true", default=None)
    vis.add_argument("--public", dest="private", action="store_false")
    ap.add_argument("--dry-run", action="store_true", help="show the card and files, upload nothing")
    args = ap.parse_args(argv)
    publish(args.run, args.repo, args.private, args.dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
