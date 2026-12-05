"""eval.outcomes: prompts whose real difficulty is known, read from public results."""

import csv

import pytest

from imr_training.eval import outcomes
from imr_training.eval.outcomes import Outcome, benchmark, final_question, read_embedllm, swebench

FIELDS = ["prompt_id", "model_id", "category_id", "label", "prompt", "model_name", "category"]


def results_file(tmp_path, rows):
    """A results CSV in EmbedLLM's layout: one row per (question, model), label 1 = answered right."""
    path = tmp_path / "val.csv"
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, FIELDS)
        writer.writeheader()
        for pid, model, label, prompt, category in rows:
            writer.writerow(
                {
                    "prompt_id": pid,
                    "model_id": model,
                    "category_id": 0,
                    "label": label,
                    "prompt": prompt,
                    "model_name": f"m{model}",
                    "category": category,
                }
            )
    return path


def answers(pid, labels, prompt, category):
    return [(pid, model, label, prompt, category) for model, label in enumerate(labels)]


# ------------------------------------------------------------------ which benchmark


@pytest.mark.parametrize(
    ("category", "expected"),
    [
        ("gsm8k", "gsm8k"),
        ("mmlu_anatomy", "mmlu"),
        ("mmlu_college_physics", "mmlu"),
        ("gpqa_main_zeroshot", "gpqa"),
        ("gpqa_diamond_zeroshot", "gpqa"),
        ("medmcqa", "medmcqa"),
        ("logiqa", "logiqa"),
    ],
)
def test_the_five_benchmarks(category, expected):
    assert benchmark(category) == expected


@pytest.mark.parametrize(
    "category",
    [
        "piqa",  # commonsense: what makes it hard for a model is not complexity
        "social_iqa",
        "truthfulqa_mc1",  # trick questions
        "mathqa",
        "asdiv",
        "gpqa_main_n_shot",  # the same questions again in other prompt formats
        "gpqa_diamond_cot_zeroshot",
        "gpqa_extended_generative_n_shot",
    ],
)
def test_everything_else_is_left_out(category):
    assert benchmark(category) is None


def test_a_few_shot_prompt_is_cut_to_the_question_asked():
    shots = "Question: 1 + 1?\nAnswer: 2\n\nQuestion: 2 + 2?\nAnswer: 4\n\n"
    assert final_question(shots + "Question: A hen lays 3 eggs a day. How many in a week?\nAnswer:") == (
        "A hen lays 3 eggs a day. How many in a week?"
    )
    assert final_question("What is the capital of France?") == "What is the capital of France?"


# ------------------------------------------------------------------ the results file


def test_difficulty_is_the_share_of_models_that_got_it_wrong(tmp_path):
    path = results_file(
        tmp_path,
        answers("7", "1110", "Easy for most: what is 2 + 2?", "mmlu_elementary_mathematics")
        + answers("8", "0001", "Hard for most: derive the propagator.", "gpqa_main_zeroshot"),
    )
    assert read_embedllm(path) == [
        Outcome("embedllm:7", "Easy for most: what is 2 + 2?", "mmlu", 0.25),
        Outcome("embedllm:8", "Hard for most: derive the propagator.", "gpqa", 0.75),
    ]


def test_a_repeated_row_counts_once_and_a_contradicted_one_counts_half(tmp_path):
    rows = answers("1", "10", "A question that appears twice in the file.", "medmcqa")
    rows += [("1", 0, "1", "A question that appears twice in the file.", "medmcqa")]  # the same answer again
    rows += [("1", 1, "1", "A question that appears twice in the file.", "medmcqa")]  # right and wrong
    (only,) = read_embedllm(results_file(tmp_path, rows))
    assert only.difficulty == pytest.approx(0.25)  # model 0: right; model 1: half right


def test_a_question_seen_in_a_format_we_leave_out_is_dropped(tmp_path):
    path = results_file(
        tmp_path,
        answers("1", "10", "Asked zero-shot and few-shot.", "gpqa_main_zeroshot")
        + answers("1", "10", "Asked zero-shot and few-shot.", "gpqa_main_n_shot")
        + answers("2", "10", "Asked in two zero-shot sets.", "gpqa_main_zeroshot")
        + answers("2", "10", "Asked in two zero-shot sets.", "gpqa_diamond_zeroshot")
        + answers("3", "11", "A commonsense question.", "piqa"),
    )
    assert [o.source_id for o in read_embedllm(path)] == ["embedllm:2"]


def test_the_same_question_with_its_choices_shuffled_is_read_once(tmp_path):
    stem = "A long physics question that two entries share word for word. " * 5
    path = results_file(
        tmp_path,
        answers("1", "10", stem + "A) x  B) y", "gpqa_main_zeroshot")
        + answers("2", "00", stem + "A) y  B) x", "gpqa_extended_zeroshot")
        + answers("3", "11", stem + "A) y  B) x", "mmlu_college_physics"),  # another benchmark: kept
    )
    assert [o.source_id for o in read_embedllm(path)] == ["embedllm:1", "embedllm:3"]


def test_questions_that_only_share_an_opening_are_all_kept(tmp_path):
    """Outside GPQA a shared opening is a shared passage or template, not a repeated question."""
    opening = "This question refers to the following information. " + "A long passage from a speech. " * 10
    path = results_file(
        tmp_path,
        answers("1", "10", opening + "Who gave the speech?", "mmlu_high_school_european_history")
        + answers("2", "00", opening + "Which reform does it defend?", "mmlu_high_school_european_history")
        + answers("3", "11", opening + "Is the argument valid?", "logiqa")
        + answers("4", "01", opening + "Which premise is unstated?", "logiqa"),
    )
    assert [o.source_id for o in read_embedllm(path)] == [f"embedllm:{i}" for i in "1234"]


def test_few_shot_arithmetic_keeps_only_its_last_question(tmp_path):
    prompt = "Question: 1 + 1?\nAnswer: 2\n\nQuestion: A train goes 60 km in an hour. How far in 3?\nAnswer:"
    (only,) = read_embedllm(results_file(tmp_path, answers("5", "01", prompt, "gsm8k")))
    assert (only.group, only.text) == ("gsm8k", "A train goes 60 km in an hour. How far in 3?")


def test_the_results_file_is_fetched_at_a_pinned_commit(monkeypatch, tmp_path):
    path = results_file(tmp_path, answers("7", "10", "What is 2 + 2?", "mmlu_elementary_mathematics"))
    asked = []
    monkeypatch.setattr(outcomes.hub, "download", lambda *a: asked.append(a) or str(path))
    assert [o.source_id for o in outcomes.embedllm("val")] == ["embedllm:7"]
    ((repo, filename, revision),) = asked
    assert (repo, filename) == ("RZ412/EmbedLLM", "val.csv")
    assert len(revision) == 40 and set(revision) <= set("0123456789abcdef")


def test_a_missing_results_file_is_an_error_not_an_empty_check(monkeypatch):
    monkeypatch.setattr(outcomes.hub, "download", lambda *a: None)
    with pytest.raises(FileNotFoundError, match=r"val\.csv"):
        outcomes.embedllm("val")


# ------------------------------------------------------------------ issues people rated


def issue(i, rating, body="It crashes on empty input."):
    return {
        "instance_id": f"repo__proj-{i}",
        "repo": "org/proj",
        "problem_statement": body,
        "difficulty": rating,
    }


def test_an_issue_carries_the_time_people_said_it_takes(monkeypatch):
    rows = [
        issue(1, "<15 min fix"),
        issue(2, "15 min - 1 hour"),
        issue(3, "1-4 hours"),
        issue(4, ">4 hours"),
        issue(5, None),  # never rated: no outcome to compare with
    ]
    monkeypatch.setattr(outcomes.hub, "table", lambda *a, **k: rows)
    found = swebench()
    assert [(o.source_id, o.group, o.difficulty) for o in found] == [
        ("swebench:repo__proj-1", "swebench", 0.0),
        ("swebench:repo__proj-2", "swebench", 1.0),
        ("swebench:repo__proj-3", "swebench", 2.0),
        ("swebench:repo__proj-4", "swebench", 3.0),
    ]
    assert found[0].text == "Fix this issue in the repository org/proj.\n\nIt crashes on empty input."


def test_a_very_long_issue_is_cut_like_a_dataset_prompt(monkeypatch):
    monkeypatch.setattr(outcomes.hub, "table", lambda *a, **k: [issue(1, "1-4 hours", "trace line\n" * 5000)])
    (only,) = swebench()
    assert len(only.text) <= 6000 and "[...]" in only.text
