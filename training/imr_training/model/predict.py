"""Ask a trained model for the type and complexity of prompts.

    python -m imr_training.model.predict "Fix the race condition in this Go worker pool"
    python -m imr_training.model.predict --model artifacts/model/run-1/final "hi there"

Long prompts are cut the same way as in training (start and end kept, `…` in between). The
complexity goes through the model's output map (output_map.py), so it is evenly spread over a
balanced mix of prompts; `complexity_raw` is the score before the map. The type confidence is the
calibrated probability of the type given.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from imr_training.model import truncate
from imr_training.model.laya_data import load_tokenizer, state_budget
from imr_training.model.output_map import OutputMap
from imr_training.model.questions import COMPLEXITY_Q, TYPE_Q, questions, score_levels
from imr_training.shared import REPO_ROOT, band_for

DEFAULT_MODEL = REPO_ROOT / "artifacts" / "model" / "run-1" / "final"


class Predictor:
    """`Predictor(model_dir)(texts)` gives one {type, type_confidence, complexity, complexity_raw,
    band, cut} per text. A saved model needs its output map; a model passed in (tests, fitting the map)
    runs without one unless `output_map` is given."""

    def __init__(
        self, model_dir: Path = DEFAULT_MODEL, agent=None, tok=None, output_map: OutputMap | None = None
    ):
        model_dir = Path(model_dir)
        if agent is None:
            if not (model_dir / "model.safetensors").exists():
                raise SystemExit(f"no trained model at {model_dir}; run ./start_training.sh first")
            output_map = output_map or OutputMap.load(model_dir)
            import laya

            agent = laya.load(str(model_dir))
        self.agent = agent
        self.stretch = output_map or OutputMap.identity()
        self.tok = tok or load_tokenizer(model_dir)
        self.budget = state_budget(self.tok)
        self.levels = score_levels()
        self.questions = questions()

    def __call__(self, texts: list[str], batch_size: int = 32) -> list[dict]:
        fitted = [truncate.fit_text(t, self.tok, self.budget) for t in texts]
        results = self.agent.predict_batch([s for s, _ in fitted], self.questions, batch_size=batch_size)
        out = []
        for r, (_, cut) in zip(results, fitted, strict=True):
            t, c = r["answers"][TYPE_Q], r["answers"][COMPLEXITY_Q]
            raw = min(max(float(c["score"]) / (self.levels - 1), 0.0), 1.0)
            complexity = self.stretch(raw)
            out.append(
                {
                    "type": t["choice"],
                    "type_confidence": float(t["answer_confidence"]),
                    "complexity": round(complexity, 4),
                    "complexity_raw": round(raw, 4),
                    "band": band_for(complexity),
                    "cut": cut,  # too long: the model saw the start and the end only
                }
            )
        return out


def main(argv: list[str] | None = None) -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("prompt", nargs="+", help="one or more prompts")
    ap.add_argument("--model", type=Path, default=DEFAULT_MODEL)
    ap.add_argument("--json", action="store_true", help="print JSON lines")
    args = ap.parse_args(argv)
    for text, r in zip(args.prompt, Predictor(args.model)(args.prompt), strict=True):
        if args.json:
            print(json.dumps({"prompt": text, **r}))
        else:
            print(f"{r['type']} ({r['type_confidence']:.2f})  complexity {r['complexity']:.2f} {r['band']}")


if __name__ == "__main__":
    main()
