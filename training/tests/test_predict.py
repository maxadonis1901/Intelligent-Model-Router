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
                    TYPE_Q: {"choice": "debugging", "confidence": 0.9, "answer_confidence": 0.7},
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
    assert out[0] == {
        "type": "debugging",
        "type_confidence": 0.7,  # the calibrated top-choice probability, not the entropy figure
        "complexity": 0.0,
        "complexity_raw": 0.0,
        "band": "trivial",
        "cut": False,
    }
    assert out[1]["complexity"] == 1.0 and out[1]["band"] == "expert"
    assert out[1]["cut"] is True  # the answer says the model only saw the start and the end
    assert "…" in agent.seen[1] and len(agent.seen[1].split()) <= 12  # cut like training data


def test_predictor_without_a_model_says_how_to_get_one(tmp_path):
    import pytest

    with pytest.raises(SystemExit, match="start_training"):
        predict.Predictor(tmp_path)


def test_the_output_map_is_applied_and_the_raw_score_kept(monkeypatch):
    from imr_training.model.output_map import POINTS, OutputMap

    monkeypatch.setattr(predict, "state_budget", lambda tok: 12)
    halved = OutputMap(tuple(i / (POINTS - 1) / 2 for i in range(POINTS)), 100)  # raw 0.5 is already the top
    p = predict.Predictor("unused", agent=FakeAgent(), tok=WordTok(), output_map=halved)
    low, high = p(["a", "b"])
    assert (low["complexity"], low["complexity_raw"]) == (0.0, 0.0)
    assert (high["complexity"], high["complexity_raw"], high["band"]) == (1.0, 1.0, "expert")


def test_a_saved_model_without_its_output_map_is_refused(tmp_path):
    import pytest

    (tmp_path / "model.safetensors").write_bytes(b"")
    with pytest.raises(SystemExit, match="output_map.json"):
        predict.Predictor(tmp_path, tok=WordTok())
