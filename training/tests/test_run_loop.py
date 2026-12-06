"""The labelling loop: one question at a time, both judges at once, saved every SAVE_EVERY questions.

Nothing received is ever lost: a stop of any kind (an error, Ctrl-C) saves first. A rerun asks only
what is still open, so no question is paid for twice.
"""

import pytest

from imr_training.labelling import run
from imr_training.labelling.judge import FakeJudge
from imr_training.labelling.pipeline import TRIES, Labeller, Prompt
from imr_training.shared import type_names

BOTH = ["claude", "openai"]
TYPES = type_names()
MODELS = {"claude": "fake-a", "openai": "fake-b"}


def prompts(n):
    return [Prompt(f"imr-{i:04d}", f"prompt number {i} " * 3, TYPES[i % 14], "train") for i in range(n)]


def lab(tmp_path, n=12, **fake):
    judges = {name: FakeJudge(name, MODELS[name], version="v4", **fake.get(name, {})) for name in BOTH}
    return Labeller(tmp_path / "labels" / "v4", judges, prompts(n))


def saves(monkeypatch):
    """Record each save: how many rows each write appended."""
    written = []
    real = run.append_jsonl_rows

    def spy(path, rows):
        written.append((path.stem, len(rows)))
        real(path, rows)

    monkeypatch.setattr(run, "append_jsonl_rows", spy)
    return written


def test_the_default_is_a_save_every_25_questions():
    assert run.SAVE_EVERY == 25


def test_every_question_goes_to_both_judges_once(tmp_path):
    lb = lab(tmp_path)
    run.label_all(lb, BOTH, poll=0)
    ids = [p.id for p in prompts(12)]
    assert lb.judges["claude"].calls == ids and lb.judges["openai"].calls == ids
    assert lb.done() == 12 and lb.manifest_path.exists()


def test_answers_are_saved_every_n_questions_and_the_rest_at_the_end(tmp_path, monkeypatch):
    written = saves(monkeypatch)
    run.label_all(lab(tmp_path), BOTH, poll=0, save_every=5)
    assert written == [
        ("claude", 5),
        ("openai", 5),
        ("claude", 5),
        ("openai", 5),
        ("claude", 2),
        ("openai", 2),
    ]


def test_ctrl_c_saves_everything_received_and_a_rerun_asks_only_what_is_open(tmp_path):
    class Pressed(FakeJudge):
        def label_one(self, prompt_id, text):
            if prompt_id == "imr-0007":
                raise KeyboardInterrupt
            return super().label_one(prompt_id, text)

    lb = lab(tmp_path)
    lb.judges["openai"] = Pressed("openai", "fake-b", version="v4")
    with pytest.raises(KeyboardInterrupt):
        run.label_all(lb, BOTH, poll=0)  # 25 per save: without the save on the way out, all 7 are lost
    again = lab(tmp_path)
    assert again.status()["judges"]["openai"]["valid"] == 7
    assert again.status()["judges"]["claude"]["valid"] == 8  # its answer to imr-0007 came in too: kept
    run.label_all(again, BOTH, poll=0)
    assert again.judges["claude"].calls == [p.id for p in prompts(12)[8:]]
    assert again.judges["openai"].calls == [p.id for p in prompts(12)[7:]]
    assert again.done() == 12


def test_a_finished_run_asks_nothing(tmp_path, capsys):
    run.label_all(lab(tmp_path), BOTH, poll=0)
    again = lab(tmp_path)
    run.label_all(again, BOTH, poll=0)
    assert again.judges["claude"].calls == [] and again.judges["openai"].calls == []
    assert "12 of 12 questions done" in capsys.readouterr().out


def test_an_unreadable_reply_is_asked_again_once_then_counted_as_failed(tmp_path):
    lb = lab(tmp_path, claude={"bad_first": {"imr-0001"}, "bad_always": {"imr-0002"}})
    run.label_all(lb, BOTH, poll=0)
    calls = lb.judges["claude"].calls
    assert calls.count("imr-0001") == 2 and calls.count("imr-0002") == TRIES == 2
    states = lb.outcomes("claude")
    assert states["imr-0001"][0] == "valid" and states["imr-0002"][0] == "failed"
    attempts = [r["attempt"] for r in lb.replies("claude") if r["prompt_id"] == "imr-0002"]
    assert attempts == [1, 2]
    again = lab(tmp_path)
    run.label_all(again, BOTH, poll=0)
    assert again.judges["claude"].calls == []  # a failed question is final: never paid for again


def test_a_retry_cut_off_by_a_stop_goes_on_from_the_try_it_reached(tmp_path):
    lb = lab(tmp_path, n=1, claude={"bad_always": {"imr-0000"}, "credits": 1})
    with pytest.raises(Exception, match="credit"):
        run.label_all(lb, BOTH, poll=0)
    again = lab(tmp_path, n=1, claude={"bad_always": {"imr-0000"}})
    assert again.open_questions(["claude"]) == [("imr-0000", {"claude": 1})]
    run.label_all(again, BOTH, poll=0)
    assert again.judges["claude"].calls == ["imr-0000"]  # the second and last try only
    assert again.outcomes("claude")["imr-0000"][0] == "failed"


def test_each_line_says_where_it_stands_and_what_was_spent(tmp_path, capsys):
    run.label_all(lab(tmp_path), BOTH, poll=0, save_every=5, label="v4 again")
    lines = capsys.readouterr().out.strip().splitlines()
    assert [line.split("] ")[1].split(",")[0] for line in lines] == [
        "v4 again: 5 of 12 questions done",
        "v4 again: 10 of 12 questions done",
        "v4 again: 12 of 12 questions done",
    ]
    assert "left" in lines[0] and "left" not in lines[-1]
    assert "spent $" in lines[-1] and "(Claude $" in lines[-1] and "OpenAI $" in lines[-1]


def test_run_all_builds_the_labels_when_every_question_is_answered(tmp_path):
    out = run.run_all(lab(tmp_path), BOTH, poll=0)
    assert out["labels"] == {"ok": 12} and out["status"]["done"] == 12
