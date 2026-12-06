"""The whole labelling pipeline against fake judges, including stops and resumes (SPEC Step 2, B5)."""

import json
import subprocess
import sys

import pytest

from imr_training.labelling.judge import FakeJudge, OutOfCredits, fake_label
from imr_training.labelling.parse import parse_label
from imr_training.labelling.pipeline import Labeller, Prompt
from imr_training.labelling.run import label_all, run_all
from imr_training.shared import REPO_ROOT, type_names

TYPES = type_names()
BOTH = ["claude", "openai"]


def prompts(n=25):
    return [Prompt(f"imr-{i:04d}", f"prompt number {i} " * 3, TYPES[i % 14], "train") for i in range(n)]


def make(tmp_path, n=25, **fake):
    """A Labeller factory: each call is a fresh process, with fresh judges, on the same folder."""

    def labeller():
        judges = {
            "claude": FakeJudge("claude", "fake-a", **fake.get("claude", {})),
            "openai": FakeJudge("openai", "fake-b", **fake.get("openai", {})),
        }
        return Labeller(tmp_path / "labels", judges, prompts(n))

    return labeller


def test_full_run_labels_everything(tmp_path):
    lab = make(tmp_path, claude={"bad_first": {"imr-0003"}}, openai={"bad_always": {"imr-0007"}})()
    out = run_all(lab, BOTH, poll=0)
    assert out["labels"] == {"ok": 24, "failed": 1}
    st = out["status"]["judges"]
    assert st["claude"]["valid"] == 25 and st["openai"]["valid"] == 24 and st["openai"]["failed"] == 1

    rows = {json.loads(x)["id"]: json.loads(x) for x in (tmp_path / "labels" / "labels.jsonl").open()}
    assert rows["imr-0007"]["status"] == "failed"
    r = rows["imr-0003"]
    a = parse_label(fake_label("claude", "imr-0003", "v3"), "v3")
    b = parse_label(fake_label("openai", "imr-0003", "v3"), "v3")
    assert (r["complexity_a"], r["complexity_b"]) == (a.overall, b.overall)
    assert r["raw_complexity"] == pytest.approx((a.overall + b.overall) / 200)
    # every raw provider reply is kept, the unreadable ones too: 25 + 1 retry, 25 + 1 retry
    replies = [json.loads(x) for p in (tmp_path / "labels" / "replies").glob("*.jsonl") for x in p.open()]
    assert len(replies) == 52 and all(row["raw"] for row in replies)
    assert {row["model"] for row in replies} == {"fake-a", "fake-b"}
    # a rerun of everything changes nothing and asks nothing
    again = make(tmp_path)()
    assert run_all(again, BOTH, poll=0)["labels"] == {"ok": 24, "failed": 1}
    assert again.judges["claude"].calls == [] and again.judges["openai"].calls == []


def test_a_stop_and_a_rerun_count_what_was_spent_once(tmp_path):
    lab = make(tmp_path, openai={"credits": 10})()
    with pytest.raises(OutOfCredits):
        label_all(lab, BOTH, poll=0)
    lab = make(tmp_path)()
    label_all(lab, BOTH, poll=0)
    assert lab.build("claude", "openai") == {"ok": 25}
    # spend is the sum over saved replies, each counted once: normal-API price, per judge
    expected = sum((600 + len(p.text) // 4) * 2 / 1e6 + 6 * 10 / 1e6 for p in prompts(25))
    assert lab.spent("claude") == pytest.approx(expected)
    assert lab.spent("openai") == pytest.approx(expected)


# ------------------------------------------------------------------ no spend cap


def test_old_cap_settings_in_env_stop_nothing(tmp_path, monkeypatch):
    """The owner pays for the whole run: a cap left over in .env, however low, is ignored."""
    for name in ("LABEL_BUDGET_USD", "OPENAI_BUDGET_USD", "ANTHROPIC_BUDGET_USD", "BAKEOFF_BUDGET_USD"):
        monkeypatch.setenv(name, "0.001")
    lab = make(tmp_path)()
    label_all(lab, BOTH, poll=0)
    assert all(j["valid"] == 25 for j in lab.status()["judges"].values())


def test_every_question_is_sent_with_no_estimate_and_no_token_count(tmp_path):
    lab = make(tmp_path, n=90)()
    assert not hasattr(lab.judges["claude"], "count_tokens")  # no per-question API call before sending
    label_all(lab, BOTH, poll=0)
    assert all(j["valid"] == 90 for j in lab.status()["judges"].values())
    assert "estimate_usd" not in json.loads(lab.manifest_path.read_text())


def test_status_reports_what_was_spent_and_no_cap(tmp_path):
    lab = make(tmp_path)()
    status = lab.status()
    assert status["spent_usd"] == {"claude": 0.0, "openai": 0.0} and status["done"] == 0
    label_all(lab, BOTH, poll=0)
    status = lab.status()
    assert set(status) == {"prompt_version", "prompts", "done", "judges", "spent_usd"}
    assert status["done"] == status["prompts"] == 25
    assert all(usd > 0 for usd in status["spent_usd"].values())


def test_nothing_is_written_before_the_first_answer(tmp_path):
    lab = make(tmp_path)()
    lab.status()
    assert not (tmp_path / "labels").exists()  # a status, or a run that stops at once, leaves no folder


# ------------------------------------------------------------------ the command line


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
    r = subprocess.run([*cmd, "run"], capture_output=True, text=True, cwd=REPO_ROOT / "training", env=env)
    assert r.returncode == 2 and "--yes" in r.stderr
    r = subprocess.run(
        [*cmd, "--fake", str(tmp_path / "srv"), "run"],
        capture_output=True,
        text=True,
        cwd=REPO_ROOT,
        env=env,
    )
    assert r.returncode == 0, r.stderr
    out = json.loads(r.stdout[r.stdout.index("\n{") :])  # progress lines first, then the result
    assert out["labels"] == {"ok": 5} and out["status"]["done"] == 5


@pytest.mark.parametrize("gone", ["estimate", "smoke", "submit", "collect", "retry"])
def test_cli_has_no_batch_smoke_or_estimate_commands(tmp_path, gone):
    from imr_training.labelling.__main__ import main

    with pytest.raises(SystemExit) as info:
        main(["--fake", str(tmp_path / "srv"), "--prompt-version", "v3", gone])
    assert info.value.code == 2  # argparse: no such command


def test_run_all_waits_for_a_provider_retries_and_builds(tmp_path):
    new = make(
        tmp_path,
        claude={"bad_first": {"imr-0003"}, "down": 2},
        openai={"bad_always": {"imr-0007"}},
    )
    naps = []
    out = run_all(new(), BOTH, poll=60, sleep=naps.append)
    assert out["labels"] == {"ok": 24, "failed": 1}
    assert naps == [60, 60]  # it waited for the judge that did not answer
    again = []
    assert run_all(new(), BOTH, poll=60, sleep=again.append)["labels"] == {"ok": 24, "failed": 1}
    assert again == []
