"""The decision log: private, bounded, readable back, and never in the way of routing."""

from __future__ import annotations

import json
import logging
import os
import stat
import sys
import threading

import pytest
from conftest import posix_only

from intelligent_model_router import DecisionLog, Router, load_config
from intelligent_model_router.engine import FakeEngine
from intelligent_model_router.log import default_path

PROMPT = "my secret plan: fix the navbar overlap"


def route(text: str = PROMPT):
    return Router({}, engine=FakeEngine()).route(text)


def test_write_and_read(tmp_path):
    log = DecisionLog(tmp_path / "d.jsonl")
    r = route()
    log.write(r, PROMPT)
    [record] = list(log.records())
    assert record["v"] == 1 and record["kind"] == "decision"
    assert record["time"].endswith("Z")
    assert {k: record[k] for k in ("id", "model", "reason", "score")} == {
        "id": r.id,
        "model": r.model,
        "reason": r.reason,
        "score": r.score,
    }


def test_the_prompt_is_kept_only_when_asked(tmp_path):
    off = DecisionLog(tmp_path / "off.jsonl")
    off.write(route(), PROMPT)
    assert "secret" not in off.path.read_text()
    assert next(off.records())["prompt_chars"] == len(PROMPT)

    on = DecisionLog(tmp_path / "on.jsonl", prompts=True)
    on.write(route(), PROMPT)
    assert next(on.records())["prompt"] == PROMPT


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX permissions")
@posix_only
def test_only_you_can_read_it(tmp_path):
    log = DecisionLog(tmp_path / "new" / "folder" / "d.jsonl")
    log.write(route())
    assert stat.S_IMODE(os.stat(log.path).st_mode) == 0o600
    assert stat.S_IMODE(os.stat(log.path.parent).st_mode) == 0o700


def test_it_is_moved_aside_when_full(tmp_path):
    log = DecisionLog(tmp_path / "d.jsonl", max_bytes=2_000)
    ids = []
    for _ in range(12):
        r = route()
        ids.append(r.id)
        log.write(r)
    assert log.old_path.exists() and log.old_path.name == "d.1.jsonl"
    assert log.path.stat().st_size <= 2_000
    kept = [rec["id"] for rec in log.records()]
    assert kept == ids[-len(kept) :]  # oldest first, newest last
    assert len(kept) < 12  # the oldest were dropped with the file before last


def test_bad_lines_are_skipped(tmp_path):
    log = DecisionLog(tmp_path / "d.jsonl")
    log.write(route())
    with log.path.open("a") as f:
        f.write('{"id": "cut off mid-wri\n[1, 2]\n')
    log.write(route())
    assert len(list(log.records())) == 2


def test_other_records_are_kept_apart(tmp_path):
    log = DecisionLog(tmp_path / "d.jsonl")
    r = route()
    log.write(r)
    log.add({"kind": "usage", "id": r.id, "output_tokens": 12})
    assert [x["kind"] for x in log.records()] == ["decision"]
    assert [x["kind"] for x in log.records(kind=None)] == ["decision", "usage"]


def test_find_by_id_or_its_start(tmp_path):
    log = DecisionLog(tmp_path / "d.jsonl")
    for rid in ("aaaa11112222", "aaaa33334444", "bbbb55556666"):
        log.add({"kind": "decision", "id": rid})

    def found(start: str) -> str:
        record = log.find(start)
        assert record is not None
        return record["id"]

    assert found("bbbb") == "bbbb55556666"
    assert found(" AAAA1111 ") == "aaaa11112222"
    assert found("aaaa33334444") == "aaaa33334444"
    assert log.find("cccc") is None
    with pytest.raises(ValueError, match="matches 2 decisions"):
        log.find("aaaa")
    with pytest.raises(ValueError, match="at least the first 4"):
        log.find("aa")


def test_find_on_an_empty_log(tmp_path):
    assert DecisionLog(tmp_path / "none.jsonl").find("abcd") is None


def test_a_log_that_cannot_be_written_never_stops_routing(tmp_path, caplog):
    blocker = tmp_path / "a-file"
    blocker.write_text("")
    log = DecisionLog(blocker / "d.jsonl")  # its folder would have to be inside a file
    with caplog.at_level(logging.WARNING, logger="intelligent_model_router"):
        log.write(route())
        log.write(route())
    assert len([r for r in caplog.records if "cannot be written" in r.message]) == 1


def test_lines_from_many_threads_stay_whole(tmp_path):
    log = DecisionLog(tmp_path / "d.jsonl")
    r = route()

    def work() -> None:
        for _ in range(50):
            log.write(r, PROMPT)

    threads = [threading.Thread(target=work) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    lines = log.path.read_text().splitlines()
    assert len(lines) == 400
    assert all(json.loads(line)["id"] == r.id for line in lines)


def test_from_config(tmp_path):
    env = {"IMR_CONFIG_HOME": str(tmp_path / "home"), "IMR_STATE_HOME": str(tmp_path / "state")}
    assert DecisionLog.from_config(load_config(cwd=tmp_path, env=env)) is None

    on = load_config(cwd=tmp_path, env={**env, "IMR_LOG": "1", "IMR_LOG_PROMPTS": "1"})
    log = DecisionLog.from_config(on, env)
    assert log is not None
    assert (log.path, log.prompts) == (tmp_path / "state" / "decisions.jsonl", True)

    elsewhere = load_config(
        cwd=tmp_path, env={**env, "IMR_LOG": "1", "IMR_LOG_PATH": str(tmp_path / "x.jsonl")}
    )
    log = DecisionLog.from_config(elsewhere, env)
    assert log is not None and log.path == tmp_path / "x.jsonl"


def test_the_default_place(tmp_path):
    assert default_path({"IMR_STATE_HOME": str(tmp_path)}) == tmp_path / "decisions.jsonl"
