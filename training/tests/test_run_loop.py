"""labelling.run: one pass over a run, and the wait loop for one run or several side by side."""

import pytest

from imr_training.labelling.judge import FakeJudge
from imr_training.labelling.pipeline import Labeller, Prompt
from imr_training.labelling.run import open_work, progress_line, step, wait
from imr_training.shared import type_names

TYPES = type_names()
BOTH = ["claude", "openai"]


def lab(tmp_path, name, n=8, **fake):
    judges = {
        "claude": FakeJudge("claude", "fake-a", tmp_path / "server" / name, **fake.get("claude", {})),
        "openai": FakeJudge("openai", "fake-b", tmp_path / "server" / name, **fake.get("openai", {})),
    }
    prompts = [Prompt(f"imr-{i:04d}", f"prompt number {i} " * 3, TYPES[i % 14], "train") for i in range(n)]
    return Labeller(tmp_path / "labels" / name, judges, prompts, cap=80.0, batch_size=4, workers=2)


def test_one_pass_sends_what_is_missing_and_says_what_is_still_open(tmp_path):
    one = lab(tmp_path, "v4")
    assert step(one, BOTH) == {"claude": {"in_flight": 8}, "openai": {"in_flight": 8}}
    assert step(one, BOTH) == {"claude": {}, "openai": {}}  # the second pass collects both batches
    assert open_work(one.status()) == {"claude": {}, "openai": {}}


def test_one_pass_retries_a_reply_that_could_not_be_read(tmp_path):
    one = lab(tmp_path, "v4", claude={"bad_in_batch": {"imr-0003"}})
    step(one, BOTH)
    assert step(one, BOTH) == {"claude": {}, "openai": {}}
    assert one.status()["judges"]["claude"]["valid"] == 8
    assert [r["prompt_id"] for r in map(dict, _rows(one.retry_file("claude")))] == ["imr-0003"]


def _rows(path):
    from imr_training.labelling.store import read_jsonl

    return read_jsonl(path)


def test_several_runs_are_waited_for_together(tmp_path, capsys):
    runs = {
        "v3": lab(tmp_path, "v3"),
        "v4 (slow)": lab(tmp_path, "v4", claude={"polls_to_end": 3}),
    }
    naps = []
    wait(runs, BOTH, poll=7, sleep=naps.append)
    assert all(open_work(run.status()) == {"claude": {}, "openai": {}} for run in runs.values())
    assert naps and set(naps) == {7}
    out = capsys.readouterr().out
    assert "v4 (slow): Claude 0/2 done" in out and "v3: Claude " in out
    # the runs share one spend cap, so each pass says what was spent once, not once per run
    assert out.count("spent $") == len(naps)
    assert all("spent $" not in line for line in out.splitlines() if "v3: " in line or "v4 (slow): " in line)


def test_a_single_run_prints_its_progress_without_a_label(tmp_path, capsys):
    one = lab(tmp_path, "v4")
    wait({"": one}, BOTH, poll=0, sleep=lambda s: None)
    line = capsys.readouterr().out.splitlines()[0]
    assert line.split("] ", 1)[1].startswith("Claude 0/2 done, OpenAI 0/2 done, spent $")
    assert progress_line(one).startswith("Claude 2/2 done, OpenAI 2/2 done, spent $")


def test_finished_runs_need_no_waiting(tmp_path):
    one = lab(tmp_path, "v4")
    wait({"": one}, BOTH, poll=0, sleep=lambda s: None)
    naps = []
    wait({"": one}, BOTH, poll=5, sleep=naps.append)
    assert naps == []


class Stuck:
    """A run whose prompts stay unsent whatever is tried: its provider takes no batch."""

    cap, judge_caps = 80.0, {}

    def collect(self, names): ...
    def submit(self, names, max_batches=None): ...
    def retry(self, names): ...

    def status(self):
        return {"judges": {"claude": {"in_flight": 0, "needs_retry": 0, "missing": 3}}}

    def progress(self):
        return {"claude": {"done": 0, "total": 1}}

    def spent_total(self):
        return 0.0


def test_waiting_gives_up_when_nothing_is_running_and_prompts_stay_open():
    naps = []
    with pytest.raises(SystemExit, match=r"nothing in flight .*'missing': 3"):
        wait({"": Stuck()}, ["claude"], poll=1, sleep=naps.append)
    assert naps == [1, 1]  # two more tries, then it stops instead of waiting for ever
