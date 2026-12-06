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


# ------------------------------------------------------------------ a drop in the middle of a download


def _dropping(*items):
    """A paginator or results stream that hands out `items`, then loses the connection."""
    yield from items
    raise httpx.ReadError("connection reset")


def test_a_drop_while_claude_results_download_is_a_clean_retry_not_a_crash():
    from types import SimpleNamespace as NS

    client = NS(messages=NS(batches=NS(results=lambda batch_id: _dropping())))
    judge = AnthropicJudge(client=client, version="v4")
    with pytest.raises(TransientError, match="ReadError"):
        list(judge.batch_results("msgbatch_1"))


@pytest.mark.parametrize("which", ["claude", "openai"])
def test_a_drop_while_listing_batches_is_a_clean_retry_not_a_crash(which):
    from types import SimpleNamespace as NS

    batch = NS(
        id="b1", metadata={}, request_counts=NS(processing=0, succeeded=1, errored=0, canceled=0, expired=0)
    )
    batch.created_at = NS(timestamp=lambda: 0.0)
    listing = lambda limit: _dropping(batch)  # noqa: E731 - the first page arrives, the next one does not
    if which == "claude":
        judge = AnthropicJudge(client=NS(messages=NS(batches=NS(list=listing))), version="v4")
    else:
        judge = OpenAIJudge(client=NS(batches=NS(list=listing)), version="v4")
    with pytest.raises(TransientError):
        judge.find_batch("imr-x", 0.0, 7, set())


@pytest.mark.parametrize("which", ["claude", "openai"])
def test_the_readiness_test_asks_the_batch_api_for_one_batch_only(which):
    from types import SimpleNamespace as NS

    asked = []
    listing = lambda limit: asked.append(limit) or iter(())  # noqa: E731
    if which == "claude":
        judge = AnthropicJudge(client=NS(messages=NS(batches=NS(list=listing))), version="v4")
    else:
        judge = OpenAIJudge(client=NS(batches=NS(list=listing)), version="v4")
    judge.can_batch()
    assert asked == [1]


# ------------------------------------------------------------------ waiting out a network drop


def _lab(tmp_path, n=8):
    judges = {
        name: FakeJudge(name, model, tmp_path / "server")
        for name, model in zip(BOTH, ("fake-a", "fake-b"), strict=True)
    }
    types = type_names()
    prompts = [Prompt(f"imr-{i:04d}", f"prompt number {i} " * 3, types[i % 14], "train") for i in range(n)]
    return Labeller(tmp_path / "labels" / "v4", judges, prompts, cap=80.0, batch_size=4, workers=2)


def test_the_run_waits_out_a_provider_that_stops_answering(tmp_path, capsys, monkeypatch):
    lab = _lab(tmp_path)
    real, drops = lab.collect, iter([True, True])

    def flaky(names=None):
        if next(drops, False):
            raise TransientError("APIConnectionError: try again later")
        return real(names)

    monkeypatch.setattr(lab, "collect", flaky)
    naps = []
    run.wait({"": lab}, BOTH, poll=300, sleep=naps.append)
    assert lab.status()["judges"]["claude"]["valid"] == 8
    out = capsys.readouterr().out
    assert out.count("did not answer") == 2 and "trying again in 5 min (1 of" in out
    assert naps[:2] == [300, 300]


def test_the_run_stops_when_a_provider_stays_down(tmp_path, monkeypatch):
    lab = _lab(tmp_path)

    def down(names=None):
        raise TransientError("APIConnectionError: try again later")

    monkeypatch.setattr(lab, "collect", down)
    naps = []
    with pytest.raises(TransientError):
        run.wait({"": lab}, BOTH, poll=300, sleep=naps.append)
    assert len(naps) == run.PATIENCE - 1  # about an hour at the default five minutes


# ------------------------------------------------------------------ the readiness test


def test_ping_says_ok_for_each_judge_that_answers_and_can_batch(tmp_path):
    judges = {name: FakeJudge(name, f"fake-{name}", tmp_path / "server", version="v4") for name in BOTH}
    results = ping(judges)
    assert [r["judge"] for r in results] == BOTH and all(r["ok"] for r in results)
    assert all(r["code"] == 0 and r["model"].startswith("fake-") for r in results)


def test_ping_tests_every_judge_and_names_the_one_out_of_credits(tmp_path):
    judges = {
        "claude": FakeJudge("claude", "fake-a", tmp_path / "server", version="v4"),
        "openai": FakeJudge("openai", "fake-b", tmp_path / "server", version="v4", credits=0),
    }
    claude, openai = ping(judges)
    assert claude["ok"] and not openai["ok"]
    assert openai["code"] == 6 and "Out of credits" in openai["detail"]


def test_ping_reports_a_reply_it_cannot_read(tmp_path):
    judges = {"claude": FakeJudge("claude", "fake-a", tmp_path / "server", version="v4", bad_always={"ping"})}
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


# ------------------------------------------------------------------ money: a guard, not a budget


def test_the_spend_guard_sits_well_above_the_whole_run(monkeypatch):
    for env in ("LABEL_BUDGET_USD", "OPENAI_BUDGET_USD", "ANTHROPIC_BUDGET_USD"):
        monkeypatch.delenv(env, raising=False)
    assert costs.budget_usd() == 300  # the bake-off and the full run are expected at $70 to $125
    assert costs.judge_budgets() == {}  # an empty account stops the run cleanly (exit 6), not a cap


# ------------------------------------------------------------------ the two scripts


def _script(name):
    return (REPO_ROOT / name).read_text()


def test_there_are_two_labelling_commands_and_they_ask_nothing():
    assert not (REPO_ROOT / "start_bakeoff.sh").exists() and not (REPO_ROOT / "finish_labeling.sh").exists()
    for name in ("test_labeling.sh", "start_labeling.sh"):
        text = _script(name)
        assert "read -r" not in text and "[y/N]" not in text, name
    assert "labelling ping --yes" in _script("test_labeling.sh")


def test_the_full_run_names_every_stop_and_reads_only_11_as_no_go():
    text = _script("start_labeling.sh")
    for code in (3, 4, 5, 6, 7, failures.ACCESS_REFUSED):
        assert f"\n    {code}) " in text, code
    after_winner = text.split("$BAKE winner)")[1].split("esac")[0]
    assert "\n    11)" in after_winner and "exit 11" in after_winner  # NO-GO stops; nothing else reads as it
    for step in ("$BAKE run --yes", "$LABEL smoke --yes", "$LABEL run --yes", "$LABEL finalize"):
        assert step in text, step
    assert "caffeinate -i" in text and "git push" in text


def test_every_message_points_at_the_one_command(monkeypatch):
    from imr_training.labelling.bakeoff import runs

    assert runs.RERUN == "./start_labeling.sh"
    labelling = dict(prompt_module.project()["labelling"], prompt_version=None)
    monkeypatch.setattr(prompt_module, "project", lambda: {"labelling": labelling})
    with pytest.raises(prompt_module.NoVersionChosen, match="start_labeling.sh"):
        prompt_module.default_version()


def test_ping_prints_lines_for_a_person_not_json(tmp_path, capsys):
    assert main(["ping", "--fake", str(tmp_path / "s"), "--prompt-version", "v4r"]) == 0
    out = capsys.readouterr().out
    with pytest.raises(json.JSONDecodeError):
        json.loads(out)  # lines for a person, not JSON
    assert "v4r" in out
