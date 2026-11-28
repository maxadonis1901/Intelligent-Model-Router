"""model.predict: Laya's answers turned into type, complexity (0-1) and band."""

from __future__ import annotations

from imr_training.model import predict
from imr_training.model.questions import COMPLEXITY_Q, TYPE_Q, questions, score_levels


class WordTok:
    def __init__(self):
        self.vocab, self.words = {}, []

    def encode(self, text, add_special_tokens=False):
        out = []
        for w in text.split():
            self.vocab.setdefault(w, len(self.words))
            if self.vocab[w] == len(self.words):
                self.words.append(w)
            out.append(self.vocab[w])
        return out

    def decode(self, ids, skip_special_tokens=True):
        return " ".join(self.words[i] for i in ids)


class FakeAgent:
    def __init__(self):
        self.seen = []

    def predict_batch(self, states, qs, batch_size=None):
        assert qs == questions()
        self.seen += states
        top = score_levels() - 1
        return [
            {
                "answers": {
                    TYPE_Q: {"choice": "debugging", "confidence": 0.9},
                    COMPLEXITY_Q: {"score": top * (i % 2)},
                }
            }
            for i, _ in enumerate(states)
        ]


def test_predictor_maps_scores_to_complexity_and_band(monkeypatch):
    monkeypatch.setattr(predict, "state_budget", lambda tok: 12)
    agent = FakeAgent()
    p = predict.Predictor("unused", agent=agent, tok=WordTok())
    long = " ".join(f"w{i}" for i in range(100))
    out = p(["hi", long])
    assert out[0] == {"type": "debugging", "type_confidence": 0.9, "complexity": 0.0, "band": "trivial"}
    assert out[1]["complexity"] == 1.0 and out[1]["band"] == "expert"
    assert "…" in agent.seen[1] and len(agent.seen[1].split()) <= 12  # cut like training data


def test_predictor_without_a_model_says_how_to_get_one(tmp_path):
    import pytest

    with pytest.raises(SystemExit, match="start_training"):
        predict.Predictor(tmp_path)
