"""./start_training.sh check: the long run refuses to start until the check passed on this machine,
with these settings."""

from __future__ import annotations

import json
import sys

import pytest

from imr_training.model import check
from imr_training.model.check import Settings


def test_without_a_check_the_long_run_is_refused(tmp_path):
    with pytest.raises(SystemExit, match="./start_training.sh check"):
        check.require(Settings(8, 8, False), tmp_path / "passed.json")


def test_a_passed_check_lets_the_same_settings_run(tmp_path):
    stamp = tmp_path / "passed.json"
    check.write_stamp(Settings(8, 8, False), {"seconds_per_update": 4.0}, stamp)
    check.require(Settings(8, 8, False), stamp)  # no exit
    assert json.loads(stamp.read_text())["seconds_per_update"] == 4.0


@pytest.mark.parametrize("other", [Settings(4, 16, False), Settings(8, 8, True)])
def test_other_settings_need_their_own_check(tmp_path, other):
    stamp = tmp_path / "passed.json"
    check.write_stamp(Settings(8, 8, False), {}, stamp)
    with pytest.raises(SystemExit, match="different settings"):
        check.require(other, stamp)


def test_a_check_from_another_machine_does_not_count(tmp_path, monkeypatch):
    stamp = tmp_path / "passed.json"
    check.write_stamp(Settings(8, 8, False), {}, stamp)
    monkeypatch.setattr(check, "machine_id", lambda: "another-mac")
    with pytest.raises(SystemExit, match="another machine"):
        check.require(Settings(8, 8, False), stamp)


def test_the_machine_is_named_by_a_hash_never_by_its_name():
    assert len(check.machine_id()) == 16
    import platform

    assert platform.node() not in check.machine_id()


def test_the_expected_time_of_the_real_run_follows_from_the_measured_speed():
    # 64,000 items, 64 per update: 1,000 updates an epoch, 3 epochs, 3.6 s each = 3 hours
    assert check.expected_hours(3.6, 64_000, Settings(8, 8, False), epochs=3) == pytest.approx(3.0)


def test_the_training_items_are_counted_from_the_labelled_questions(tmp_path):
    rows = [{"gold": {"type": {}, "complexity": {}}}, {"gold": {"complexity": {}}}]
    path = tmp_path / "train.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert check.training_items(path) == 3


def test_a_training_step_streams_its_lines_and_hands_back_the_last_one():
    seen = []
    script = "print('epoch 1'); print('{\"finished\": false, \"updates\": 14}')"
    out = check.train_step(["-c", script], python=sys.executable, echo=seen.append)
    assert out == {"finished": False, "updates": 14}
    assert seen[0] == "epoch 1"


def test_a_training_step_that_crashes_fails_the_check():
    with pytest.raises(check.CheckFailed, match="exit 3"):
        check.train_step(["-c", "raise SystemExit(3)"], python=sys.executable, echo=lambda s: None)


def test_a_training_step_shows_each_line_as_it_is_printed():
    # through a pipe Python holds output back until it exits unless told not to buffer
    script = "import sys, time; print('first'); time.sleep(5); print('{}')"
    seen, times = [], []
    import time

    start = time.monotonic()
    check.train_step(
        ["-c", script],
        python=sys.executable,
        echo=lambda s: (seen.append(s), times.append(time.monotonic() - start)),
    )
    assert seen[0] == "first" and times[0] < 4
