"""Upload the demo in space/ to Hugging Face as a public Space: <your-hf-name>/intelligent-model-router.

    python -m imr_training.publish_space             # lists the files, asks once, uploads
    python -m imr_training.publish_space --dry-run   # lists the files, uploads nothing

Needs HF_TOKEN (a write token) in .env. The token is read, never printed.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Callable
from pathlib import Path

from imr_training.publish import token_from_env
from imr_training.shared import REPO_ROOT

SPACE = REPO_ROOT / "space"
NAME = "intelligent-model-router"
# What the Space needs: the app, its logic, its card and its requirements. Never the tests.
FILES = ("README.md", "app.py", "explain.py", "requirements.txt")


def publish_space(
    repo: str | None = None,
    dry_run: bool = False,
    api=None,
    token: str | None = None,
    ask: Callable[[str], str] = input,
    out=sys.stdout,
    folder: Path = SPACE,
) -> dict:
    missing = [f for f in FILES if not (folder / f).exists()]
    if missing:
        raise SystemExit(f"{folder} is missing {', '.join(missing)}")
    print(f"Space folder: {folder}", file=out)
    for f in FILES:
        print(f"  {f}", file=out)
    if dry_run:
        print("Dry run: nothing uploaded.", file=out)
        return {"uploaded": False, "repo": repo or f"<your-hf-name>/{NAME}", "files": len(FILES)}
    token = token or token_from_env()
    if not token:
        raise SystemExit(
            "HF_TOKEN is not set. Create a write token at https://huggingface.co/settings/tokens"
            " and add the line HF_TOKEN=... to .env (never commit it)."
        )
    if api is None:
        from huggingface_hub import HfApi

        api = HfApi()
    repo_id = repo or f"{api.whoami(token=token)['name']}/{NAME}"
    url = f"https://huggingface.co/spaces/{repo_id}"
    if ask(f"Upload {len(FILES)} files to {url} as a public Space? Type yes: ").strip().lower() != "yes":
        print("Not uploaded.", file=out)
        return {"uploaded": False, "repo": repo_id, "files": len(FILES)}
    api.create_repo(repo_id, token=token, repo_type="space", space_sdk="gradio", private=False, exist_ok=True)
    api.upload_folder(
        repo_id=repo_id,
        repo_type="space",
        folder_path=str(folder),
        allow_patterns=list(FILES),
        token=token,
        commit_message="Update the demo",
    )
    print(f"Uploaded: {url}", file=out)
    print("Hugging Face builds it now; the first build takes a few minutes.", file=out)
    return {"uploaded": True, "repo": repo_id, "files": len(FILES)}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--repo", help=f"override <your-hf-name>/{NAME}")
    ap.add_argument("--dry-run", action="store_true", help="list the files, upload nothing")
    args = ap.parse_args(argv)
    publish_space(args.repo, args.dry_run)
    return 0


if __name__ == "__main__":
    sys.exit(main())
