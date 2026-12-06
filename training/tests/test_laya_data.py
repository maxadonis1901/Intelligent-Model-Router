"""Conversion to Laya's training format and the start+end truncation rule."""

from __future__ import annotations

import pytest
from laya.train import items_from_rows, target_from_gold, to_internal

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


def _ex(type_, a="debugging", b="debugging", complexity=0.5, flat_a=0.4, flat_b=0.6):
    return Example(
        "imr-1", "Fix my code", "train", "grid", complexity, flat_a, flat_b, 40, 60, type_, a, b, "debugging"
    )


def test_type_target_is_one_hot_and_disagreements_teach_complexity_only():
    assert laya_data.type_target(_ex("debugging")) == {"debugging": 1.0}
    disagreed = _ex(None, "debugging", "backend_logic")
    with pytest.raises(ValueError):
        laya_data.type_target(disagreed)
    keep, complexity_only = laya_data.trainable([_ex("debugging"), disagreed])
    assert keep == [_ex("debugging"), disagreed] and complexity_only == 1


def expected_level(target):
    return sum(int(level) * p for level, p in target.items())


@pytest.mark.parametrize(
    ("complexity", "flat_a", "flat_b"),
    [(0.5, 0.5, 0.5), (0.5, 0.1, 0.9), (0.05, 0.0, 0.3), (0.97, 0.99, 0.6), (0.0, 0.0, 0.0), (1.0, 1.0, 1.0)],
)
def test_the_complexity_target_is_centred_on_the_flat_score(complexity, flat_a, flat_b):
    k = score_levels()
    target = laya_data.flat_target(_ex("debugging", complexity=complexity, flat_a=flat_a, flat_b=flat_b))
    assert sum(target.values()) == pytest.approx(1.0)
    assert expected_level(target) == pytest.approx(complexity * (k - 1), abs=1e-5)


def test_the_target_is_wider_where_the_judges_placed_the_prompt_further_apart():
    def spread(target):
        mean = expected_level(target)
        return sum(p * (int(level) - mean) ** 2 for level, p in target.items())

    agreed = laya_data.flat_target(_ex("debugging", flat_a=0.5, flat_b=0.5))
    apart = laya_data.flat_target(_ex("debugging", flat_a=0.1, flat_b=0.9))
    assert spread(apart) > spread(agreed)


def test_a_row_whose_types_differ_gives_laya_one_complexity_item():
    disagreed = _ex(None, "debugging", "backend_logic")
    rows = [laya_data.case(e, WordTok(), budget=50)[0] for e in (_ex("debugging"), disagreed)]
    assert set(rows[1]["gold"]) == {COMPLEXITY_Q}
    cfg = laya_data.model_config()
    for row, expected in zip(rows, (2, 1), strict=True):
        items, skipped = items_from_rows(FakeHeadTok(), [row], cfg["max_len"], cfg["head_max_len"])
        assert len(items) == expected and not skipped


class FakeHeadTok(WordTok):
    """Enough of a tokenizer for laya.common.build_head: special ids and a call that returns ids."""

    mask_token, mask_token_id, cls_token_id, sep_token_id = "[MASK]", 10**6, 10**6 + 1, 10**6 + 2

    def __init__(self, per_word=1):
        super().__init__()
        self.per_word = per_word

    def __call__(self, text, add_special_tokens=False, truncation=False, max_length=None, **_):
        ids = [i * self.per_word + k for i in self.encode(text) for k in range(self.per_word)]
        return {"input_ids": ids[:max_length] if truncation and max_length else ids}


def test_check_options_passes_when_every_type_fits():
    out = laya_data.check_options(FakeHeadTok())
    assert out[TYPE_Q]["options"] == 24


def test_check_options_stops_when_laya_would_cut_type_names():
    with pytest.raises(SystemExit, match="cut the options"):
        laya_data.check_options(FakeHeadTok(per_word=12))


def test_case_is_accepted_by_laya():
    row, cut = laya_data.case(_ex("debugging"), WordTok(), 50)
    assert not cut and row["state"] == "Fix my code"
    assert set(row["questions"]) == {TYPE_Q, COMPLEXITY_Q}
    names = type_names()
    for qid, q in row["questions"].items():
        target = target_from_gold(to_internal(qid, q), row["gold"][qid])
        assert sum(target) == pytest.approx(1.0)
        if qid == TYPE_Q:
            assert len(target) == len(names)
            assert target[names.index("debugging")] == pytest.approx(1.0)
        else:
            assert len(target) == score_levels()


def test_questions_cover_all_types_and_bands():
    q = questions()
    assert q[TYPE_Q]["criteria"] == type_names() and len(type_names()) == 24
    assert len(q[COMPLEXITY_Q]["criteria"]) == score_levels() == 5
