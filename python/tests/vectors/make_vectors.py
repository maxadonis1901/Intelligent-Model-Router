"""Write the engine test vectors: what the training `Predictor` says about 200 prompts.

The library's engine must give the same type and a complexity within 0.01 for each of them
(tests/test_engine_vectors.py). Run again only when the model changes, from the repo root:

    .venv/bin/python python/tests/vectors/make_vectors.py

Needs the training package (`pip install -e "training[dev]"`) and the model in the Hugging Face cache
(or `--model DIR`). Inference only; nothing is trained.
"""

from __future__ import annotations

import argparse
import json
import random
from collections import defaultdict
from importlib.metadata import version
from pathlib import Path

from intelligent_model_router.engine.source import DEFAULT_REVISION, ModelSource, resolve

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
OUT = HERE / "engine-vectors.json"

# Pool -> how many test-split prompts. The grid share is spread over its types and levels.
PER_POOL = {"grid": 110, "coding_agent": 30, "short_ask": 20, "followup": 15}
LONGEST = 5  # plus the longest test prompts, so cut prompts are well covered

EDGE_CASES = [
    "",
    " ",
    "hi",
    "?",
    "thanks!",
    "what are my upcoming tasks",
    "continue",
    "fix the tests",
    "Écris un poème sur la mer, s'il te plaît.",
    "请把这段代码改成异步的,并解释为什么。",
    "🙂🙂🙂 can you make this button pop more? 🎨",
    "def f(x):\n    return x*2\n\n# why does f('3') give '33'?",
    "SELECT u.id, COUNT(o.id) FROM users u LEFT JOIN orders o ON o.user_id = u.id GROUP BY u.id;",
    "Design a multi-region, strongly consistent ledger service with exactly-once payouts, "
    "a migration plan from the current single Postgres, and a failure analysis.",
    "Prove that every bounded monotone sequence of real numbers converges.",
    "x" * 5000,
    "word " * 3000,
    "\n" * 200 + "what is 2+2",
    "Traceback (most recent call last):\n"
    + '  File "app.py", line 3, in <module>\n' * 150
    + "KeyError: 'id'",
    "Refactor this module:\n"
    + "\n".join(f"def handler_{i}(req):\n    return db.get(req.id_{i})" for i in range(300)),
]


def pick(rows: list[dict], seed: int = 20261207) -> list[dict]:
    rng = random.Random(seed)
    test = [r for r in rows if r.get("split") == "test"]
    chosen: list[dict] = []
    for pool, n in PER_POOL.items():
        rows_in = sorted((r for r in test if r.get("pool") == pool), key=lambda r: r["id"])
        if pool == "grid":  # round-robin over (type, level) cells so every corner is in
            cells: dict[tuple, list[dict]] = defaultdict(list)
            for r in rows_in:
                cells[(r.get("type_hint"), r.get("level_hint"))].append(r)
            for cell in cells.values():
                rng.shuffle(cell)
            keys = sorted(cells, key=str)
            rng.shuffle(keys)
            taken: list[dict] = []
            while len(taken) < n and any(cells.values()):
                for k in keys:
                    if cells[k] and len(taken) < n:
                        taken.append(cells[k].pop())
            chosen += taken
        else:
            chosen += rng.sample(rows_in, min(n, len(rows_in)))
    seen = {r["id"] for r in chosen}
    longest = sorted((r for r in test if r["id"] not in seen), key=lambda r: -len(r["text"]))[:LONGEST]
    return chosen + longest


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--model", type=Path, help="a model folder (default: the pinned model in the cache)")
    args = ap.parse_args(argv)

    import torch
    from imr_training.model.predict import Predictor

    folder = args.model or resolve(ModelSource(offline=True), progress=False)
    rows = [json.loads(line) for line in (REPO / "dataset" / "questions.jsonl").open(encoding="utf-8")]
    prompts = [{"id": r["id"], "pool": r["pool"], "text": r["text"]} for r in pick(rows)]
    prompts += [{"id": f"edge-{i:02d}", "pool": "edge", "text": t} for i, t in enumerate(EDGE_CASES)]

    predictor = Predictor(folder)
    scored = predictor([p["text"] for p in prompts])
    device = str(getattr(predictor.agent, "device", "unknown"))
    body = {
        "about": "training Predictor output for these prompts; the library must match (same type, "
        "complexity within 0.01). Made by python/tests/vectors/make_vectors.py.",
        "model_revision": None if args.model else DEFAULT_REVISION,
        "laya": version("laya"),
        "torch": torch.__version__,
        "device": device,
        "vectors": [{**p, "expected": s} for p, s in zip(prompts, scored, strict=True)],
    }
    OUT.write_text(json.dumps(body, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    cut = sum(v["expected"]["cut"] for v in body["vectors"])
    print(f"wrote {len(body['vectors'])} vectors ({cut} cut) on {device} to {OUT.relative_to(REPO)}")


if __name__ == "__main__":
    main()
