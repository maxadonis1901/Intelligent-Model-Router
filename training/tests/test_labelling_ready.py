"""The two labelling commands: the readiness test (ping) and the full run that stops with a reason.

A refused key or model is a clean stop with its own exit code; a provider that stops answering is
waited for before the run gives up; the scripts ask nothing and name every stop.
"""

import json

import httpx2 as httpx  # the HTTP library the anthropic and openai SDKs use
import pytest

from imr_training.labelling import costs, failures, run
from imr_training.labelling import prompt as prompt_module
from imr_training.labelling.__main__ import main
from imr_training.labelling.anthropic_judge import AnthropicJudge
from imr_training.labelling.bakeoff import runs as bakeoff_runs
from imr_training.labelling.judge import AccessRefused, FakeJudge, TransientError
from imr_training.labelling.openai_judge import OpenAIJudge
from imr_training.labelling.ping import ping
from imr_training.labelling.pipeline import Labeller, Prompt
from imr_training.shared import REPO_ROOT, type_names

BOTH = ["claude", "openai"]


def _response(status):
    return httpx.Response(status, request=httpx.Request("POST", "https://example.invalid/v1"))


def _raises(e):
    def fn():
        raise e

    return fn


# ------------------------------------------------------------------ a refused key or model


@pytest.mark.parametrize(
    "status, cls", [(401, "AuthenticationError"), (403, "PermissionDeniedError"), (404, "NotFoundError")]
)
def test_anthropic_refusing_the_key_or_model_is_a_clean_stop(status, cls):
    import anthropic

    judge = AnthropicJudge(client=object(), version="v4")
    with pytest.raises(AccessRefused) as info:
        judge._call(_raises(getattr(anthropic, cls)("no", response=_response(status), body=None)))
    assert info.value.provider == "Anthropic" and info.value.key == "ANTHROPIC_API_KEY"
    assert str(status) in str(info.value)


@pytest.mark.parametrize(
    "status, cls", [(401, "AuthenticationError"), (403, "PermissionDeniedError"), (404, "NotFoundError")]
)
def test_openai_refusing_the_key_or_model_is_a_clean_stop(status, cls):
    import openai

    judge = OpenAIJudge(client=object(), version="v4")
    with pytest.raises(AccessRefused) as info:
        judge._call(_raises(getattr(openai, cls)("no", response=_response(status), body=None)))
    assert info.value.provider == "OpenAI" and info.value.key == "OPENAI_API_KEY"


def test_a_refused_key_has_its_own_exit_code_and_says_what_to_fix():
    code, message = failures.explain(AccessRefused("OpenAI", "OPENAI_API_KEY", "HTTP 401: bad key", "gpt-x"))
    assert code == failures.ACCESS_REFUSED == 12
    assert "OPENAI_API_KEY" in message and "gpt-x" in message and "./start_labeling.sh" in message
    assert AccessRefused in failures.STOPS


# ------------------------------------------------------------------ waiting out a network drop


def _lab(tmp_path, n=8, down=0):
    judges = {
        name: FakeJudge(name, model, down=down if name == "openai" else 0)
        for name, model in zip(BOTH, ("fake-a", "fake-b"), strict=True)
    }
    types = type_names()
    prompts = [Prompt(f"imr-{i:04d}", f"prompt number {i} " * 3, types[i % 14], "train") for i in range(n)]
    return Labeller(tmp_path / "labels" / "v4", judges, prompts)


def test_the_run_waits_out_a_provider_that_stops_answering(tmp_path, capsys):
    lab = _lab(tmp_path, down=2)
    naps = []
    run.label_all(lab, BOTH, poll=300, sleep=naps.append)
    assert lab.status()["judges"]["claude"]["valid"] == 8 and lab.status()["judges"]["openai"]["valid"] == 8
    out = capsys.readouterr().out
    assert out.count("did not answer") == 2 and "trying again in 5 min (1 of" in out
    assert naps == [300, 300]


def test_the_run_stops_when_a_provider_stays_down_and_keeps_what_it_has(tmp_path):
    lab = _lab(tmp_path, down=10**6)
    naps = []
    with pytest.raises(TransientError):
        run.label_all(lab, BOTH, poll=300, sleep=naps.append)
    assert len(naps) == run.PATIENCE - 1  # about an hour at the default five minutes
    assert lab.status()["judges"]["claude"]["valid"] == 1  # Claude answered the first question: saved


# ------------------------------------------------------------------ the readiness test


def test_ping_says_ok_for_each_judge_that_answers():
    judges = {name: FakeJudge(name, f"fake-{name}", version="v4") for name in BOTH}
    results = ping(judges)
    assert [r["judge"] for r in results] == BOTH and all(r["ok"] for r in results)
    assert all(r["code"] == 0 and r["model"].startswith("fake-") for r in results)


def test_ping_tests_every_judge_and_names_the_one_out_of_credits():
    judges = {
        "claude": FakeJudge("claude", "fake-a", version="v4"),
        "openai": FakeJudge("openai", "fake-b", version="v4", credits=0),
    }
    claude, openai = ping(judges)
    assert claude["ok"] and not openai["ok"]
    assert openai["code"] == 6 and "Out of credits" in openai["detail"]


def test_ping_reports_a_reply_it_cannot_read():
    judges = {"claude": FakeJudge("claude", "fake-a", version="v4", bad_always={"ping"})}
    (result,) = ping(judges)
    assert not result["ok"] and result["code"] == 1 and "could not be read" in result["detail"]


def test_ping_works_before_any_judge_prompt_is_locked(tmp_path, monkeypatch, capsys):
    labelling = dict(prompt_module.project()["labelling"], prompt_version=None)
    monkeypatch.setattr(prompt_module, "project", lambda: {"labelling": labelling})
    assert main(["ping", "--fake", str(tmp_path / "server")]) == 0
    out = capsys.readouterr().out
    assert out.count("OK") == 2 and "v4" in out
    assert not (tmp_path / "server" / "labels").exists()  # nothing is labelled


def test_ping_spends_money_so_it_needs_yes_for_real_judges(tmp_path):
    with pytest.raises(SystemExit):
        main(["ping"])


# ------------------------------------------------------------------ money: no cap, and Ctrl-C


def test_there_is_no_spend_cap_anywhere():
    """The owner pays for the whole run. An empty account still stops it cleanly (exit 6)."""
    assert not hasattr(costs, "budget_usd") and not hasattr(costs, "judge_budgets")
    assert not hasattr(bakeoff_runs, "spend_cap")
    settings = prompt_module.project()["labelling"]
    assert not any("budget" in key or "estimate" in key for key in settings), settings
    assert "BUDGET" not in (REPO_ROOT / ".env.example").read_text()


def test_ctrl_c_is_a_clean_stop_with_its_own_code(monkeypatch, capsys):
    from imr_training.labelling import __main__ as cli

    def pressed(argv):
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "_main", pressed)
    assert main(["status"]) == failures.INTERRUPTED == 130
    err = capsys.readouterr().err
    assert "Ctrl-C" in err and "sends nothing twice" in err and "./start_labeling.sh" in err
    assert "saved" in failures.interrupted()


# ------------------------------------------------------------------ the scripts


SCRIPTS = ("test_labeling.sh", "start_bakeoff.sh", "start_labeling.sh", "finalize_labeling.sh")


def _script(name):
    return (REPO_ROOT / name).read_text()


def test_there_are_three_steps_and_a_readiness_test_and_none_asks_anything():
    for name in SCRIPTS:
        text = _script(name)
        assert "read -r" not in text and "[y/N]" not in text, name
    assert "labelling ping --yes" in _script("test_labeling.sh")
    assert not (REPO_ROOT / "finish_labeling.sh").exists()


def test_every_stop_is_named_once_for_all_three_steps():
    lib = _script("scripts/labeling-lib.sh")
    for code in (4, 6, 8, failures.ACCESS_REFUSED, failures.INTERRUPTED):
        assert f"\n    {code}) " in lib, code
    for gone in ("\n    5) ", "\n    7) ", "batch", "smoke", "estimate", "BUDGET_USD"):
        assert gone not in lib, gone
    for name in SCRIPTS[1:]:
        text = _script(name)
        assert f"RERUN=./{name}" in text and ". scripts/labeling-lib.sh" in text, name
        assert "batch" not in text and "smoke" not in text, name


def test_the_bakeoff_reads_only_11_as_no_go_and_locks_the_winner():
    text = _script("start_bakeoff.sh")
    after_winner = text.split("$BAKE winner)")[1].split("esac")[0]
    assert "\n  11)" in after_winner and "exit 11" in after_winner  # NO-GO stops; nothing else reads as it
    assert "$BAKE run --yes" in text and "$BAKE lock" in text
    assert "stay_awake" in text and "trap 'stopped 130' INT" in text


def test_labelling_only_labels_and_can_be_run_again():
    text = _script("start_labeling.sh")
    assert "$LABEL run --yes || stopped $?" in text
    assert "stay_awake" in text and "trap 'stopped 130' INT" in text
    for elsewhere in ("$BAKE", "finalize", "git push"):
        assert elsewhere not in text.split("set -eu")[1].replace("./finalize_labeling.sh", ""), elsewhere


def test_finalizing_needs_every_answer_then_commits_and_pushes():
    text = _script("finalize_labeling.sh")
    assert "Run ./start_labeling.sh first" in text and "$LABEL finalize" in text
    assert "git push" in text and "$LABEL run" not in text and "$BAKE" not in text


def test_every_message_points_at_the_right_script(monkeypatch):
    from imr_training.labelling.bakeoff import runs

    assert runs.RERUN == "./start_bakeoff.sh"
    labelling = dict(prompt_module.project()["labelling"], prompt_version=None)
    monkeypatch.setattr(prompt_module, "project", lambda: {"labelling": labelling})
    with pytest.raises(prompt_module.NoVersionChosen, match="start_bakeoff.sh"):
        prompt_module.default_version()


def test_ping_prints_lines_for_a_person_not_json(tmp_path, capsys):
    assert main(["ping", "--fake", str(tmp_path / "s"), "--prompt-version", "v4r"]) == 0
    out = capsys.readouterr().out
    with pytest.raises(json.JSONDecodeError):
        json.loads(out)  # lines for a person, not JSON
    assert "v4r" in out
