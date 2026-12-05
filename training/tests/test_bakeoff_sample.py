"""bakeoff.sample: the prompts every judge prompt version is tried on."""

import random
from collections import Counter

import pytest
from bakeoff_helpers import BENCHMARKS, RATINGS, SMALL, dataset, exams, issues

from imr_training.eval.outcomes import Outcome
from imr_training.labelling.bakeoff.sample import Recipe, build_sample, even_take, saved_sample
from imr_training.labelling.pipeline import load_prompts
from imr_training.labelling.store import read_jsonl


def small(seed=1, **more):
    return build_sample(dataset(), exams(), issues(), seed, SMALL, **more)


def test_a_small_group_gives_all_it_has_and_the_rest_share_what_is_left():
    sizes = {"mmlu": 1157, "medmcqa": 375, "gsm8k": 112, "gpqa": 86, "logiqa": 60}
    assert even_take(sizes, 300) == dict.fromkeys(sizes, 60)
    assert even_take({0.0: 194, 1.0: 261, 2.0: 42, 3.0: 3}, 150) == {3.0: 3, 2.0: 42, 0.0: 52, 1.0: 53}
    assert even_take({"a": 2, "b": 1}, 10) == {"a": 2, "b": 1}  # nothing more to give
    assert sum(even_take({"a": 100, "b": 100, "c": 100}, 10).values()) == 10


def test_the_real_recipe_is_600_prompts_and_100_repeats():
    r = Recipe()
    assert r.grid + r.short_ask + r.coding_agent == 150
    assert (r.embedllm, r.swebench, r.repeat_one_in) == (300, 150, 6)


def test_every_part_comes_in_the_size_asked():
    rows = small()
    assert [r["id"] for r in rows] == [f"bo-{i:04d}" for i in range(1, 63)]
    assert Counter(r["part"] for r in rows) == {"ours": 30, "embedllm": 20, "swebench": 12}
    assert len({r["source_id"] for r in rows}) == len(rows)


def test_our_prompts_come_from_training_spread_over_types_and_pools():
    ours = [r for r in small() if r["part"] == "ours"]
    assert Counter(r["pool"] for r in ours) == {"grid": 23, "short_ask": 3, "coding_agent": 4}
    assert {r["split"] for r in ours} == {"train"}
    assert len({r["type_hint"] for r in ours if r["pool"] == "grid"}) == 23
    assert all(r["difficulty"] is None and r["group"] == r["pool"] for r in ours)


def test_exam_questions_are_spread_evenly_over_the_benchmarks():
    known = [r for r in small() if r["part"] == "embedllm"]
    assert Counter(r["group"] for r in known) == even_take(BENCHMARKS, 20)
    assert Counter(r["group"] for r in known)["logiqa"] == 2  # the small benchmark is in whole
    by_id = {o.source_id: o for o in exams()}
    assert all(r["difficulty"] == by_id[r["source_id"]].difficulty for r in known)


def test_rated_issues_are_spread_evenly_over_the_ratings():
    known = [r for r in small() if r["part"] == "swebench"]
    assert Counter(r["difficulty"] for r in known) == even_take(RATINGS, 12)
    assert {r["group"] for r in known} == {"swebench"}


def test_the_same_seed_draws_the_same_sample_whatever_order_the_sources_come_in():
    shuffled = [dataset(), exams(), issues()]
    for source in shuffled:
        random.Random(0).shuffle(source)
    assert build_sample(*shuffled, 1, SMALL) == small()
    assert [r["source_id"] for r in small(seed=2)] != [r["source_id"] for r in small()]


def test_one_prompt_in_three_of_each_part_is_labelled_twice():
    assert Counter(r["part"] for r in small() if r["repeat"]) == {"ours": 10, "embedllm": 6, "swebench": 4}


def test_a_very_long_question_is_cut_like_a_dataset_prompt():
    long = [Outcome(f"embedllm:long-{i}", "passage " * 2000, "mmlu", 0.5) for i in range(40)]
    rows = build_sample(dataset(), long, issues(), 1, SMALL)
    assert all(len(r["text"]) <= 6000 for r in rows)


def test_a_source_that_is_too_small_is_an_error_not_a_smaller_sample():
    with pytest.raises(ValueError, match=r"swebench.*3 of 12"):
        build_sample(dataset(), exams(), issues({0.0: 3}), 1, SMALL)
    with pytest.raises(ValueError, match=r"short_ask"):
        build_sample([p for p in dataset() if p.pool != "short_ask"], exams(), issues(), 1, SMALL)


def test_the_sample_is_drawn_once_and_then_read_from_its_file(tmp_path):
    path, calls = tmp_path / "bakeoff" / "sample.jsonl", []
    first = saved_sample(path, lambda: calls.append(1) or small())
    again = saved_sample(path, lambda: calls.append(1) or small(seed=9))
    assert first == again == read_jsonl(path) and calls == [1]
    prompts = load_prompts([path])  # what the labelling pipeline reads
    assert [p.id for p in prompts] == [r["id"] for r in first]
    assert {p.pool for p in prompts} == {"grid", "short_ask", "coding_agent", "embedllm", "swebench"}
