"""Conversion to Laya's training format and the start+end truncation rule."""

from __future__ import annotations

import pytest
from laya.train import target_from_gold, to_internal

from imr_training.eval.data import Example
from imr_training.model import laya_data, truncate
from imr_training.model.questions import COMPLEXITY_Q, TYPE_Q, questions, score_levels
from imr_training.shared import type_names


class WordTok:
    """A stand-in tokenizer: one id per whitespace word (the ellipsis is one word)."""

    def __init__(self):
        self.vocab: dict[str, int] = {}
        self.words: list[str] = []

    def encode(self, text, add_special_tokens=False):
        out = []
        for w in text.split():
            if w not in self.vocab:
                self.vocab[w] = len(self.words)
                self.words.append(w)
            out.append(self.vocab[w])
        return out

    def decode(self, ids, skip_special_tokens=True):
        return " ".join(self.words[i] for i in ids)


def test_keep_ends_short_input_untouched():
    assert truncate.keep_ends([1, 2, 3], 10, [0]) == [1, 2, 3]


def test_keep_ends_keeps_start_and_end():
    ids = list(range(100))
    out = truncate.keep_ends(ids, 11, [-1])
    assert len(out) == 11
    assert out == [0, 1, 2, 3, 4, -1, 95, 96, 97, 98, 99]


def test_keep_ends_rejects_tiny_budget():
    with pytest.raises(ValueError):
        truncate.keep_ends(list(range(10)), 2, [-1])


def test_fit_text_matches_keep_ends_and_fits():
    tok = WordTok()
    text = " ".join(f"w{i}" for i in range(50))
    out, cut = truncate.fit_text(text, tok, 9)
    assert cut
    assert out == "w0 w1 w2 w3 … w46 w47 w48 w49"
    assert len(tok.encode(out)) <= 9
    same, cut2 = truncate.fit_text("short one", tok, 9)
    assert (same, cut2) == ("short one", False)


def test_level_split_endpoints_and_middle():
    assert laya_data.level_split(0, 5) == {0: 1.0}
    assert laya_data.level_split(100, 5) == {4: 1.0}
    assert laya_data.level_split(50, 5) == {2: 1.0}
    s = laya_data.level_split(60, 5)  # 2.4 on the level scale
    assert s[2] == pytest.approx(0.6) and s[3] == pytest.approx(0.4)
    with pytest.raises(ValueError):
        laya_data.level_split(101, 5)


@pytest.mark.parametrize("a,b", [(0, 0), (10, 90), (64, 70), (100, 100), (33, 41)])
def test_complexity_target_expected_level_is_the_average(a, b):
    k = score_levels()
    t = laya_data.complexity_target(a, b)
    assert sum(t.values()) == pytest.approx(1.0)
    expected = sum(int(lv) * p for lv, p in t.items())
    assert expected == pytest.approx((a + b) / 200 * (k - 1), abs=1e-5)


def _ex(type_, a="debugging", b="debugging"):
    return Example("imr-1", "Fix my code", "train", 0.5, 40, 60, type_, a, b, "debugging")


def test_type_target_one_hot_or_split():
    assert laya_data.type_target(_ex("debugging")) == {"debugging": 1.0}
    assert laya_data.type_target(_ex(None, "debugging", "backend_logic")) == {
        "debugging": 0.5,
        "backend_logic": 0.5,
    }


def test_case_is_accepted_by_laya():
    row, cut = laya_data.case(_ex(None, "debugging", "backend_logic"), WordTok(), 50)
    assert not cut and row["state"] == "Fix my code"
    assert set(row["questions"]) == {TYPE_Q, COMPLEXITY_Q}
    names = type_names()
    for qid, q in row["questions"].items():
        target = target_from_gold(to_internal(qid, q), row["gold"][qid])
        assert sum(target) == pytest.approx(1.0)
        if qid == TYPE_Q:
            assert len(target) == len(names)
            assert target[names.index("debugging")] == pytest.approx(0.5)
        else:
            assert len(target) == score_levels()


def test_questions_cover_all_types_and_bands():
    q = questions()
    assert q[TYPE_Q]["criteria"] == type_names() and len(type_names()) == 24
    assert len(q[COMPLEXITY_Q]["criteria"]) == score_levels() == 5
