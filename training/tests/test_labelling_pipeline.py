"""The whole labelling pipeline against fake judges, including crashes and resumes (SPEC Step 2, B5)."""

import json
import subprocess
import sys

import pytest

from imr_training.labelling.judge import FakeJudge, fake_label
from imr_training.labelling.parse import parse_label
from imr_training.labelling.pipeline import Labeller, Prompt
from imr_training.labelling.smoke import pick_smoke, smoke_report, spearman
from imr_training.shared import REPO_ROOT, type_names

TYPES = type_names()


def prompts(n=25):
    return [Prompt(f"imr-{i:04d}", f"prompt number {i} " * 3, TYPES[i % 14], "train") for i in range(n)]


def make(tmp_path, n=25, batch_size=10, **fake):
    def judges():
        return {
            "claude": FakeJudge("claude", "fake-a", tmp_path / "server", **fake.get("claude", {})),
            "openai": FakeJudge("openai", "fake-b", tmp_path / "server", **fake.get("openai", {})),
        }

    def labeller():
        return Labeller(tmp_path / "labels", judges(), prompts(n), batch_size=batch_size)

    return labeller


def test_full_run_labels_everything(tmp_path):
    new = make(tmp_path, claude={"bad_in_batch": {"imr-0003"}}, openai={"bad_always": {"imr-0007"}})
    lab = new()
    created = lab.submit(["claude", "openai"])
    assert len(created) == 6  # 25 prompts in batches of 10, for each judge
    assert lab.status()["judges"]["claude"]["in_flight"] == 25
    assert lab.collect() == {"collected": 6}
    st = lab.status()["judges"]
    assert st["claude"]["needs_retry"] == 1 and st["openai"]["needs_retry"] == 1
    assert lab.retry(["claude", "openai"]) == {"valid": 1, "failed": 1}
    assert lab.build("claude", "openai") == {"ok": 24, "failed": 1}

    rows = {json.loads(x)["id"]: json.loads(x) for x in (tmp_path / "labels" / "labels.jsonl").open()}
    assert rows["imr-0007"]["status"] == "failed"
    r = rows["imr-0003"]
    a = parse_label(fake_label("claude", "imr-0003", "v3"), "v3")
    b = parse_label(fake_label("openai", "imr-0003", "v3"), "v3")
    assert (r["complexity_a"], r["complexity_b"]) == (a.overall, b.overall)
    assert r["raw_complexity"] == pytest.approx((a.overall + b.overall) / 200)
    # every raw provider reply is kept
    batch_rows = [json.loads(x) for p in (tmp_path / "labels" / "batches").rglob("*.jsonl") for x in p.open()]
    assert len(batch_rows) == 50 and all(row["raw"] for row in batch_rows)
    # a rerun of everything changes nothing and creates no batch
    assert lab.submit(["claude", "openai"]) == [] and lab.retry(["claude", "openai"]) == {}
    assert len(FakeJudge("claude", "fake-a", tmp_path / "server").server_batches()) == 3


def test_rerun_never_resubmits_in_flight_batches(tmp_path):
    lab = make(tmp_path, claude={"polls_to_end": 3}, openai={"polls_to_end": 3})()
    first = lab.submit(["claude", "openai"])
    assert lab.collect() == {"running": 6}
    assert lab.submit(["claude", "openai"]) == []
    assert lab.collect() == {"running": 6}
    assert lab.collect() == {"collected": 6}
    assert len(first) == 6


def test_crash_after_batch_created_is_adopted_not_duplicated(tmp_path):
    new = make(tmp_path, claude={"crash_after_create": 2})
    with pytest.raises(KeyboardInterrupt):
        new().submit(["claude", "openai"])
    m = json.loads((tmp_path / "labels" / "manifest.json").read_text())
    assert [b["status"] for b in m["batches"]] == ["submitted", "creating"]

    lab = make(tmp_path)()  # a fresh process: no crash this time
    lab.submit(["claude", "openai"])
    server = FakeJudge("claude", "fake-a", tmp_path / "server").server_batches()
    assert len(server) == 3  # batch 2 was found at the provider, not created again
    ids = [pid for b in server for pid, _ in b["items"]]
    assert len(ids) == len(set(ids)) == 25
    lab.collect()
    assert lab.build("claude", "openai") == {"ok": 25}


def test_crash_before_provider_call_is_abandoned_and_resubmitted(tmp_path):
    lab = make(tmp_path)()
    real_create = lab.judges["claude"].create_batch

    def dies(items, local_id):
        raise KeyboardInterrupt("killed before the request left")

    lab.judges["claude"].create_batch = dies
    with pytest.raises(KeyboardInterrupt):
        lab.submit(["claude"])
    lab.judges["claude"].create_batch = real_create
    lab.submit(["claude"])
    m = json.loads((tmp_path / "labels" / "manifest.json").read_text())
    assert [b["status"] for b in m["batches"]].count("abandoned") == 1
    assert len(lab.judges["claude"].server_batches()) == 3


def test_crash_while_collecting_then_resume_counts_spend_once(tmp_path):
    new = make(tmp_path, claude={"crash_in_results": 2})
    lab = new()
    lab.submit(["claude", "openai"])
    with pytest.raises(KeyboardInterrupt):
        lab.collect()
    lab = make(tmp_path)()
    lab.collect()
    lab.collect()
    assert lab.build("claude", "openai") == {"ok": 25}
    # spend equals the sum over replies, counted once
    expected = sum(
        (600 + len(p.text) // 4) * 2 / 2e6 + 6 * 10 / 2e6 for p in prompts(25)
    )  # batch price, per judge
    assert lab.spent("claude") == pytest.approx(expected)
    assert lab.spent("openai") == pytest.approx(expected)


def test_expired_batch_prompts_go_back_into_a_new_batch(tmp_path):
    lab = make(tmp_path, claude={"expire": {1}})()
    lab.submit(["claude"])
    lab.collect()
    assert lab.status()["judges"]["claude"]["missing"] == 10
    lab.submit(["claude"])
    lab.collect()
    assert lab.status()["judges"]["claude"]["valid"] == 25


# ------------------------------------------------------------------ no spend cap


def test_old_cap_settings_in_env_stop_nothing(tmp_path, monkeypatch):
    """The owner pays for the whole run: a cap left over in .env, however low, is ignored."""
    for name in ("LABEL_BUDGET_USD", "OPENAI_BUDGET_USD", "ANTHROPIC_BUDGET_USD", "BAKEOFF_BUDGET_USD"):
        monkeypatch.setenv(name, "0.001")
    lab = make(tmp_path)()
    assert len(lab.submit(["claude", "openai"])) == 6
    lab.collect()
    assert all(j["valid"] == 25 for j in lab.status()["judges"].values())


def test_every_batch_is_sent_with_no_estimate_and_no_token_count(tmp_path):
    lab = make(tmp_path, n=90)()
    assert not hasattr(lab.judges["claude"], "count_tokens")  # no per-prompt API call before sending
    created = lab.submit(["claude", "openai"])
    assert len(created) == 8  # 90 prompts in batches of 10, four in flight per judge at most
    assert all("estimate_usd" not in b for b in lab.manifest()["batches"])
    lab.collect()
    lab.submit(["claude", "openai"])
    lab.collect()
    lab.submit(["claude", "openai"])
    lab.collect()
    assert all(j["valid"] == 90 for j in lab.status()["judges"].values())


def test_status_reports_what_was_spent_and_no_cap(tmp_path):
    lab = make(tmp_path)()
    lab.submit(["claude", "openai"])
    status = lab.status()
    assert status["spent_usd"] == {"claude": 0.0, "openai": 0.0}  # sent, not collected: nothing paid yet
    lab.collect()
    status = lab.status()
    assert set(status) == {"prompt_version", "prompts", "judges", "batches", "spent_usd"}
    assert all(usd > 0 for usd in status["spent_usd"].values())


def test_a_rerun_collects_batches_already_sent_and_sends_none_twice(tmp_path):
    """What a Ctrl-C leaves: batches at the provider and a manifest. A fresh run picks them up."""
    new = make(tmp_path)
    new().submit(["claude", "openai"])
    sent = sorted(b["id"] for b in new().judges["claude"].server_batches())
    again = new()
    assert again.submit(["claude", "openai"]) == []  # everything missing is already in flight
    again.collect()
    assert sorted(b["id"] for b in again.judges["claude"].server_batches()) == sent
    assert all(j["valid"] == 25 for j in again.status()["judges"].values())


def test_spearman():
    assert spearman([1, 2, 3, 4], [10, 20, 30, 40]) == pytest.approx(1.0)
    assert spearman([1, 2, 3, 4], [4, 3, 2, 1]) == pytest.approx(-1.0)
    # tied values share their average rank: ranks (1, 2.5, 2.5, 4) vs (1, 3, 2, 4) -> 4.5 / sqrt(4.5 * 5)
    assert spearman([1, 2, 2, 3], [1, 3, 2, 4]) == pytest.approx(4.5 / (4.5 * 5) ** 0.5)
    assert spearman([1, 1, 1], [1, 2, 3]) != spearman([1, 1, 1], [1, 2, 3])  # undefined: nan


def test_smoke_report_with_fake_judges(tmp_path):
    from imr_training.labelling.smoke import run_smoke

    lab = make(tmp_path, n=60)()
    assert run_smoke(lab, ["claude", "openai"], 28, seed=1) == {"claude": 28, "openai": 28}
    assert run_smoke(lab, ["claude", "openai"], 28, seed=1) == {"claude": 0, "openai": 0}
    rep = smoke_report(lab, "claude", "openai", 28, seed=1)
    assert rep["both_valid"] == 28 and len(rep["examples"]) == 10
    assert rep["models"] == {"claude": "fake-a", "openai": "fake-b"}
    gaps = [abs(e["gap"]) for e in rep["examples"][:5]]
    assert gaps == sorted(gaps, reverse=True)
    assert sum(rep["distribution"]["claude"]["histogram_10"]) == 28
    assert "full_run_estimate" not in rep  # no estimate: the run sends everything
    assert len({p.type_hint for p in pick_smoke(prompts(60), 28, 1)}) == 14


def test_cli_refuses_paid_commands_without_yes(tmp_path):
    rows = tmp_path / "p.jsonl"
    rows.write_text("".join(json.dumps(p.__dict__) + "\n" for p in prompts(5)))
    cmd = [
        sys.executable,
        "-m",
        "imr_training.labelling",
        "--prompts",
        str(rows),
        "--root",
        str(tmp_path / "l"),
        "--prompt-version",
        "v3",
    ]
    env = {"PATH": ""}
    r = subprocess.run([*cmd, "submit"], capture_output=True, text=True, cwd=REPO_ROOT / "training", env=env)
    assert r.returncode == 2 and "--yes" in r.stderr
    r = subprocess.run(
        [*cmd, "--fake", str(tmp_path / "srv"), "submit"],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        env=env,
    )
    assert r.returncode == 0, r.stderr
    assert json.loads(r.stdout)["status"]["judges"]["claude"]["in_flight"] == 5


def test_cli_has_no_estimate_command(tmp_path):
    from imr_training.labelling.__main__ import main

    with pytest.raises(SystemExit) as info:
        main(["--fake", str(tmp_path / "srv"), "--prompt-version", "v3", "estimate"])
    assert info.value.code == 2  # argparse: no such command


def test_run_all_waits_retries_and_builds(tmp_path):
    from imr_training.labelling.run import run_all

    new = make(
        tmp_path,
        claude={"bad_in_batch": {"imr-0003"}, "polls_to_end": 3},
        openai={"bad_always": {"imr-0007"}},
    )
    lab = new()
    naps = []
    out = run_all(lab, ["claude", "openai"], poll=60, max_batches=None, sleep=naps.append)
    assert out["labels"] == {"ok": 24, "failed": 1}
    assert naps and all(n == 60 for n in naps)  # it waited for the slow judge
    # a rerun after everything is done sends nothing new and does not wait
    again = []
    assert run_all(new(), ["claude", "openai"], poll=60, max_batches=None, sleep=again.append)["labels"] == {
        "ok": 24,
        "failed": 1,
    }
    assert again == []
    assert len(FakeJudge("claude", "fake-a", tmp_path / "server").server_batches()) == 3


def test_a_crashed_batch_is_never_matched_to_a_batch_of_a_run_folder_beside_it(tmp_path):
    """Claude batches carry no metadata, so the match is by time and size: a bake-off folder's batch
    of the same size, sent seconds earlier, must not be taken over as this folder's lost one."""
    beside = tmp_path / "bakeoff-v3"
    beside.mkdir()
    sibling = {"judge": "claude", "id": "sibling-batch", "status": "submitted", "model": "fake-a"}
    (beside / "manifest.json").write_text(
        json.dumps({"version": 1, "prompt_version": "v3", "batches": [sibling]})
    )

    lab = make(tmp_path)()
    real_create = lab.judges["claude"].create_batch

    def dies(items, local_id):
        raise KeyboardInterrupt("killed before the request left")

    lab.judges["claude"].create_batch = dies
    with pytest.raises(KeyboardInterrupt):
        lab.submit(["claude"])
    lab.judges["claude"].create_batch = real_create
    seen = []

    def by_time_and_size(local_id, created_after, n_requests, known):
        seen.append(set(known))
        return None if "sibling-batch" in known else "sibling-batch"

    lab.judges["claude"].find_batch = by_time_and_size
    lab.submit(["claude"])
    m = json.loads((tmp_path / "labels" / "manifest.json").read_text())
    assert "sibling-batch" not in [b.get("id") for b in m["batches"]]
    assert seen and all("sibling-batch" in k for k in seen)
