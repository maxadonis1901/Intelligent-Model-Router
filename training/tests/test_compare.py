"""The paid comparison (eval/compare), with fake providers only: nothing here sends a request."""

from __future__ import annotations

from types import SimpleNamespace

import pytest
import requests

from imr_training.eval.compare import __main__ as cli
from imr_training.eval.compare import report, rubric, run, scorers
from imr_training.eval.compare.scorers import INFO, Scored
from imr_training.labelling.judge import AccessRefused, OutOfCredits, Reply, TransientError

# ------------------------------------------------------------------ the rubric


def test_a_direct_answer_is_one_whole_number_from_0_to_100():
    assert rubric.parse_number("57") == 0.57
    assert rubric.parse_number(" 100.\n") == 1.0
    assert rubric.parse_number("0") == 0.0
    for bad in ("101", "57 because it is hard", "about 50", "", None, "5 7", "-3"):
        assert rubric.parse_number(bad) is None, bad


def test_the_expected_level_runs_from_0_to_1_and_needs_a_spread_of_levels():
    assert rubric.expected_level({0: 1, 1: 0, 2: 0, 3: 0, 4: 0}) == 0.0
    assert rubric.expected_level({0: 0, 1: 0, 2: 0, 3: 0, 4: 1}) == 1.0
    assert rubric.expected_level({0: 0.5, 4: 0.5}) == 0.5
    assert rubric.expected_level({0: 0.2, 1: 0.2, 2: 0.2, 3: 0.2, 4: 0.2}) == pytest.approx(0.5)
    assert rubric.expected_level({}) is None
    assert rubric.expected_level({2: 1.0}) is None  # one level: no scale to place it on


def test_every_asked_scorer_gets_the_same_five_bands():
    assert len(rubric.LEVELS) == 5
    for name, _ in rubric.LEVELS:
        assert name in rubric.DIRECT_SYSTEM
    assert "Reply with the number only" in rubric.DIRECT_SYSTEM
    assert rubric.direct_message("hi") == "<prompt>\nhi\n</prompt>"


# ------------------------------------------------------------------ choosing scorers


def test_skip_and_only_take_scorers_or_providers():
    assert scorers.pick(skip=["openai"]) == [
        n for n in scorers.ORDER if n not in ("luna", "gpt", "judge-openai")
    ]
    assert scorers.pick(only=["free"]) == ["laya", "length", "random", "tfidf"]
    assert scorers.pick(only=["anthropic", "jev"]) == ["jev", "judge-claude", "opus"]
    assert scorers.pick(only=["anthropic"], skip=["opus"]) == ["judge-claude"]
    with pytest.raises(ValueError, match="unknown"):
        scorers.pick(skip=["routellm"])


def test_the_judges_run_on_exam_questions_only_and_free_scorers_cost_nothing():
    assert INFO["judge-claude"].sets == ("exams",) and INFO["judge-openai"].sets == ("exams",)
    for name in ("laya", "length", "random", "tfidf"):
        assert INFO[name].model is None and run.estimate(name, "x" * 400) == 0.0
    for name in ("jev", "luna", "opus", "gpt", "judge-claude", "judge-openai"):
        assert run.estimate(name, "x" * 400) > 0


def test_free_scores_are_steady():
    assert scorers.length_scores(["ab", "abcd"]) == [2.0, 4.0]
    a, b = scorers.random_scores(["p1", "p2"]), scorers.random_scores(["p1", "p2"])
    assert a == b and a[0] != a[1] and all(0 <= x < 1 for x in a)


# ------------------------------------------------------------------ jev


class FakeHTTP:
    def __init__(self, status, body=None, text=""):
        self.calls = []
        self.status, self.body, self.text = status, body, text

    def __call__(self, url, json=None, headers=None, timeout=None):  # noqa: A002
        self.calls.append((url, json, headers))
        body = self.body
        return SimpleNamespace(status_code=self.status, text=self.text or "", json=lambda: body)


def test_jev_sends_one_score_question_and_reads_the_levels():
    body = {
        "model": "jev-1.14.0",
        "answers": {
            "complexity": {
                "type": "score",
                "score": 3.0,
                "probabilities": {"0": 0, "1": 0, "2": 0, "3": 1, "4": 0},
            }
        },
        "usage": {"input_tokens": 120, "output_tokens": 1},
    }
    post = FakeHTTP(200, body)
    got = scorers.JevScorer(post=post, key="k").score_one("Prove it.")
    assert got.score == 0.75 and got.error is None and got.model == "jev-1.14.0"
    assert got.usage == {"input_tokens": 120, "output_tokens": 1}
    url, sent, headers = post.calls[0]
    assert url == scorers.JEV_URL and headers == {"Authorization": "Bearer k"}
    assert sent["model"] == "jev-latest" and sent["state"] == "Prove it."
    assert len(sent["questions"]["complexity"]["criteria"]) == 5


def test_jev_falls_back_to_its_score_without_probabilities():
    body = {"answers": {"complexity": {"type": "score", "score": 2.0}}, "usage": {}}
    assert scorers.JevScorer(post=FakeHTTP(200, body), key="k").score_one("x").score == 0.5


@pytest.mark.parametrize(
    ("status", "text", "raised"),
    [
        (402, "", OutOfCredits),
        (403, "insufficient credit balance", OutOfCredits),
        (401, "bad key", AccessRefused),
        (403, "forbidden", AccessRefused),
        (429, "slow down", TransientError),
        (529, "", TransientError),
        (503, "", TransientError),
    ],
)
def test_jev_failures_become_the_labelling_stops(status, text, raised):
    with pytest.raises(raised):
        scorers.JevScorer(post=FakeHTTP(status, text=text), key="k").score_one("x")


def test_a_prompt_jev_will_never_take_is_saved_as_an_error():
    got = scorers.JevScorer(post=FakeHTTP(400, text="max_tokens_exceeded"), key="k").score_one("x")
    assert got.score is None and got.error.startswith("errored:http_400")


def test_a_dropped_connection_to_jev_is_waited_on():
    def post(*args, **kwargs):
        raise requests.ConnectionError("down")

    with pytest.raises(TransientError):
        scorers.JevScorer(post=post, key="k").score_one("x")


# ------------------------------------------------------------------ OpenAI and Anthropic


def _dumped(body):
    return SimpleNamespace(model_dump=lambda mode="json": body)


def _openai_client(**endpoints):
    return SimpleNamespace(**{k: SimpleNamespace(create=v) for k, v in endpoints.items()})


def test_luna_reads_the_probabilities_and_converts_usage():
    sent = {}

    def create(**kwargs):
        sent.update(kwargs)
        return _dumped(
            {
                "model": "gpt-6-luna-2026-11-01",
                "answers": [
                    {
                        "type": "score",
                        "score": 1,
                        "probabilities": [
                            {"label": n, "probability": p, "value": i}
                            for i, (n, p) in enumerate(
                                zip([n for n, _ in rubric.LEVELS], [0, 1, 0, 0, 0], strict=True)
                            )
                        ],
                    }
                ],
                "usage": {
                    "input_tokens": 200,
                    "input_tokens_details": {"cached_tokens": 50},
                    "output_tokens": 3,
                },
            }
        )

    got = scorers.LunaScorer(client=_openai_client(decisions=create)).score_one("hello")
    assert got.score == 0.25 and got.model == "gpt-6-luna-2026-11-01"
    assert got.usage["input_tokens"] == 150 and got.usage["cache_read_input_tokens"] == 50
    assert sent["model"] == "gpt-6-luna" and sent["input"] == "hello"
    assert [lv["label"] for lv in sent["questions"][0]["levels"]] == [n for n, _ in rubric.LEVELS]


def test_a_luna_refusal_is_saved_as_an_error():
    def create(**kwargs):
        return _dumped({"model": "gpt-6-luna", "answers": [{"type": "refusal"}], "usage": {}})

    got = scorers.LunaScorer(client=_openai_client(decisions=create)).score_one("x")
    assert got.score is None and got.error == "errored:refusal"


def _responses_body(text, status="completed"):
    return {
        "model": "gpt-6.2-sol",
        "status": status,
        "output": [{"type": "message", "content": [{"type": "output_text", "text": text}]}],
        "usage": {
            "input_tokens": 400,
            "output_tokens": 90,
            "output_tokens_details": {"reasoning_tokens": 80},
        },
    }


def test_gpt_asked_directly_answers_with_a_number():
    sent = {}

    def create(**kwargs):
        sent.update(kwargs)
        return _dumped(_responses_body("64"))

    got = scorers.GptScorer(client=_openai_client(responses=create)).score_one("x")
    assert got.score == 0.64 and got.error is None and got.usage["output_tokens"] == 90
    assert sent["reasoning"] == {"effort": "low"} and sent["store"] is False
    assert sent["input"][0]["content"][0]["text"] == rubric.DIRECT_SYSTEM


def test_gpt_unreadable_or_cut_off_is_an_error():
    def unreadable(**kwargs):
        return _dumped(_responses_body("I think about 60"))

    def cut(**kwargs):
        return _dumped(_responses_body("", status="incomplete"))

    assert (
        scorers.GptScorer(client=_openai_client(responses=unreadable)).score_one("x").error
        == "errored:unreadable"
    )
    assert scorers.GptScorer(client=_openai_client(responses=cut)).score_one("x").error.startswith("errored:")


def _message(text, stop="end_turn"):
    usage = SimpleNamespace(
        input_tokens=300, output_tokens=150, cache_creation_input_tokens=0, cache_read_input_tokens=0
    )
    content = [SimpleNamespace(type="thinking", thinking="..."), SimpleNamespace(type="text", text=text)]
    return SimpleNamespace(stop_reason=stop, content=content, usage=usage, model="claude-opus-5-5")


def test_opus_reads_the_text_after_its_thinking():
    sent = {}

    def create(**kwargs):
        sent.update(kwargs)
        return _message("12")

    client = SimpleNamespace(messages=SimpleNamespace(create=create))
    got = scorers.OpusScorer(client=client).score_one("what time is it")
    assert got.score == 0.12 and got.usage["output_tokens"] == 150
    assert sent["output_config"] == {"effort": "low"} and "thinking" not in sent
    assert sent["max_tokens"] >= 2000 and sent["system"] == rubric.DIRECT_SYSTEM


@pytest.mark.parametrize(
    ("stop", "error"), [("refusal", "errored:refusal"), ("max_tokens", "errored:max_tokens")]
)
def test_an_opus_refusal_or_cut_off_reply_is_an_error(stop, error):
    client = SimpleNamespace(messages=SimpleNamespace(create=lambda **kw: _message("", stop)))
    got = scorers.OpusScorer(client=client).score_one("x")
    assert got.score is None and got.error == error and got.usage["input_tokens"] == 300


# ------------------------------------------------------------------ the judges


class FakeJudge:
    name, model = "claude", "claude-sonnet-5-5"

    def __init__(self, replies):
        self.replies = list(replies)

    def label_one(self, prompt_id, text):
        return Reply(prompt_id, self.replies.pop(0), {"input_tokens": 10, "output_tokens": 5}, None, {})


def test_a_judge_score_is_its_overall_with_the_criteria_breaking_ties():
    low = scorers.judge_score("debugging,0,0,0,0,0,64")
    high = scorers.judge_score("debugging,4,4,4,4,4,64")
    assert low < high < scorers.judge_score("debugging,0,0,0,0,0,65")
    assert scorers.judge_score("debugging,4,4,4,4,4,100") == 1.0
    assert scorers.judge_score("debugging,0,0,0,0,0,0") == 0.0


def test_an_unreadable_judge_reply_is_asked_once_more():
    judge = FakeJudge(["nonsense", "debugging,2,2,2,2,2,50"])
    got = scorers.JudgeScorer(judge).score_one("x")
    assert got.score is not None and got.usage == {"input_tokens": 20, "output_tokens": 10}
    got = scorers.JudgeScorer(FakeJudge(["nonsense", "still nonsense"])).score_one("x")
    assert got.score is None and got.error == "errored:unreadable"


# ------------------------------------------------------------------ the run: saves, resume, caps


def _sample(n_exams=60, n_ours=10):
    rows = [
        {
            "id": f"e{i}",
            "set": "exams",
            "text": "q" * (50 + i),
            "group": "mmlu" if i % 2 else "gsm8k",
            "difficulty": i / n_exams,
        }
        for i in range(n_exams)
    ]
    rows += [
        {
            "id": f"o{i}",
            "set": "ours",
            "text": "p" * 80,
            "group": "grid",
            "complexity": i / n_ours,
            "flat_a": i / n_ours,
            "flat_b": (i + (1 if i % 3 else -1)) / n_ours,
        }
        for i in range(n_ours)
    ]
    return rows


class FakeScorer:
    """Opus's name and prices; answers 0.5 at a fixed usage unless told otherwise per text."""

    info = INFO["opus"]

    def __init__(self, raises=None):
        self.asked = []
        self.raises = raises or {}

    def score_one(self, text):
        self.asked.append(text)
        if text in self.raises:
            raise self.raises[text]
        return Scored(0.5, {"input_tokens": 1000, "output_tokens": 100}, None, "claude-opus-5-5")


def _per_prompt():
    return run.reply_cost({"input_tokens": 1000, "output_tokens": 100}, "claude-opus-5-5")


def test_answers_are_saved_every_25_and_a_rerun_asks_only_what_is_missing(tmp_path):
    sample = _sample()
    seen = []
    first = FakeScorer()
    done = run.run_paid(first, sample, cap=100, folder=tmp_path, workers=3, say=lambda p: seen.append(p.done))
    assert seen == [25, 50, 70] and done.done == done.total == 70 and len(first.asked) == 70
    again = FakeScorer()
    run.run_paid(again, sample, cap=100, folder=tmp_path)
    assert again.asked == []
    assert run.spent(tmp_path)["anthropic"] == pytest.approx(70 * _per_prompt())
    rows = run.answers("opus", tmp_path)
    assert {r["set"] for r in rows.values()} == {"exams", "ours"} and all(r["ms"] >= 0 for r in rows.values())


def test_limit_takes_the_first_prompts_of_each_set(tmp_path):
    fake = FakeScorer()
    run.run_paid(fake, _sample(), cap=100, folder=tmp_path, limit=5)
    assert sorted(run.answers("opus", tmp_path)) == sorted(
        [f"e{i}" for i in range(5)] + [f"o{i}" for i in range(5)]
    )


def test_a_batch_that_could_pass_the_cap_is_not_sent(tmp_path):
    fake = FakeScorer()
    with pytest.raises(run.CapReached) as stop:
        run.run_paid(fake, _sample(), cap=0.0001, folder=tmp_path)
    assert fake.asked == [] and not run.answers_file("opus", tmp_path).exists()
    assert "IMR_COMPARE_CAP_ANTHROPIC" in str(stop.value)
    # Room for one batch, measured from the first: it stops before the second
    fake = FakeScorer()
    with pytest.raises(run.CapReached):
        run.run_paid(fake, _sample(), cap=40 * _per_prompt(), folder=tmp_path)
    assert len(fake.asked) == 25 and len(run.answers("opus", tmp_path)) == 25


def test_out_of_credits_saves_the_rest_of_the_batch_then_stops(tmp_path):
    sample = _sample()
    fake = FakeScorer(raises={sample[3]["text"]: OutOfCredits("Anthropic", "billing")})
    with pytest.raises(OutOfCredits):
        run.run_paid(fake, sample, cap=100, folder=tmp_path)
    saved = run.answers("opus", tmp_path)
    assert len(saved) == 24 and sample[3]["id"] not in saved


def test_a_provider_that_is_down_is_waited_on_then_the_run_stops(tmp_path):
    clock = [0.0]

    def sleep(seconds):
        clock[0] += seconds

    class Flaky(FakeScorer):
        def score_one(self, text):
            self.asked.append(text)
            if len(self.asked) < 3:
                raise TransientError("HTTP 529")
            return super().score_one(text)

    flaky = Flaky()
    got, _ = run.ask(flaky, "x", sleep=sleep, clock=lambda: clock[0])
    assert got.score == 0.5 and clock[0] == 6.0  # 2 s, then 4 s

    class Down(FakeScorer):
        def score_one(self, text):
            raise TransientError("HTTP 503")

    with pytest.raises(run.ProviderDown):
        run.ask(Down(), "x", sleep=sleep, clock=lambda: clock[0])


def test_caps_come_from_the_environment():
    assert run.caps({}) == run.DEFAULT_CAPS
    assert run.caps({"IMR_COMPARE_CAP_OPENAI": "2.5"})["openai"] == 2.5
    with pytest.raises(ValueError, match="number of dollars"):
        run.caps({"IMR_COMPARE_CAP_OPENAI": "ten"})


def test_the_plan_uses_real_costs_once_there_are_answers(tmp_path):
    sample = _sample()
    run.run_paid(FakeScorer(), sample, cap=100, folder=tmp_path, limit=5)
    have, want, dollars, measured = run.counts(["opus"], sample, tmp_path)["opus"]
    assert (have, want, measured) == (10, 70, True) and dollars == pytest.approx(60 * _per_prompt())
    assert run.counts(["jev"], sample, tmp_path)["jev"][3] is False


def test_the_sample_is_drawn_once_and_kept(tmp_path):
    path = tmp_path / "sample.jsonl"
    calls = []

    def build():
        calls.append(1)
        return _sample(4, 2)

    assert run.load_sample(path, build) == run.load_sample(path, build) and calls == [1]


# ------------------------------------------------------------------ the report


def test_the_report_ranks_scorers_against_real_difficulty(tmp_path):
    sample = _sample(120, 30)
    run.run_free("length", lambda rows: scorers.length_scores([r["text"] for r in rows]), sample, tmp_path)
    run.run_free("random", lambda rows: scorers.random_scores([r["id"] for r in rows]), sample, tmp_path)
    # a perfect laya on the exams, the final label on our prompts
    run.run_free(
        "laya", lambda rows: [r.get("difficulty", r.get("complexity")) for r in rows], sample, tmp_path
    )
    run.run_paid(FakeScorer(), sample, cap=100, folder=tmp_path, limit=10)
    page = report.page(sample, tmp_path)
    assert page.startswith("# Comparison report")
    assert "RouteLLM" in page and "semantic-router" in page
    assert "Not run yet:" in page and "jev (TypeSafe System One)" in page
    assert "| laya (ours) | 120 |" in page and "**1.000**" in page
    assert "the ceiling" in page and "clearly worse" in page
    assert "| laya (ours) | 0.096 | 0.246 | 0.396 | 0.496 |" in page
    assert "| Claude Opus 5.5, asked directly | claude-opus-5-5 | 20 | 0 |" in page


# ------------------------------------------------------------------ the command


def test_run_needs_yes_and_unknown_names_are_refused():
    with pytest.raises(SystemExit) as e:
        cli.main(["run"])
    assert e.value.code == 2
    with pytest.raises(SystemExit) as e:
        cli.main(["plan", "--skip", "routellm"])
    assert e.value.code == 2


def test_a_missing_key_stops_before_anything_is_asked(monkeypatch, capsys):
    monkeypatch.setattr(run, "load_sample", lambda: _sample(4, 2))
    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    monkeypatch.setattr(cli, "run_all", lambda *a: pytest.fail("nothing may be asked"))
    assert cli.main(["run", "--yes", "--only", "jev"]) == 12
    assert "TYPESAFE_API_KEY" in capsys.readouterr().err


def test_a_cap_stops_only_its_own_provider(monkeypatch):
    monkeypatch.setattr(run, "caps", lambda: {"anthropic": 1.0, "openai": 1.0, "typesafe": 1.0})
    ran = []

    def run_paid(scorer, *args, **kwargs):
        ran.append(scorer.info.name)
        if scorer.info.name == "judge-claude":
            raise run.CapReached("anthropic", 1.0, 1.0, 0.5)
        return run.Progress(1, 1, 0.0)

    monkeypatch.setattr(run, "run_paid", run_paid)
    monkeypatch.setattr(scorers, "paid", lambda name: SimpleNamespace(info=INFO[name]))
    lines, capped = cli.run_all(["jev", "judge-claude", "opus", "gpt"], [], None, None)
    assert ran == ["jev", "judge-claude", "gpt"] and [c.provider for c in capped] == ["anthropic"]
    assert any(line.startswith("opus: not run") for line in lines)


def test_the_script_passes_options_through_and_names_its_stops():
    text = (run.REPO_ROOT / "start_comparison.sh").read_text()
    assert "RERUN=./start_comparison.sh" in text and ". scripts/labeling-lib.sh" in text
    assert '$COMPARE run --yes "$@"' in text and '$COMPARE plan "$@"' in text
    assert "\n  7)" in text and "\n  12)" in text and "stopped" in text
    assert ".env" in text and "cat .env" not in text and "source .env" not in text


# ------------------------------------------------------------------ the readiness check


def _fixed(easy, hard, usage=None, model="m"):
    from imr_training.eval.compare import ping

    return lambda text: Scored(easy if text == ping.EASY else hard, usage or {}, None, model)


def test_ping_is_ok_when_the_hard_prompt_scores_higher_and_warns_when_not():
    from imr_training.eval.compare import ping

    ok = ping.check("opus", _fixed(0.1, 0.9, {"input_tokens": 300, "output_tokens": 200}, "claude-opus-5-5"))
    assert ok["ok"] and not ok["warn"] and "easy 0.10, hard 0.90" in ok["detail"] and "$0." in ok["detail"]
    flipped = ping.check("jev", _fixed(0.7, 0.3))
    assert flipped["ok"] and flipped["warn"]
    assert ping.lines([ok, flipped])[1].startswith("WARN jev")


def test_ping_names_each_failure_and_checks_every_scorer():
    from imr_training.eval.compare import ping

    def refused(text):
        raise AccessRefused("TypeSafe", "TYPESAFE_API_KEY", "HTTP 401: the key", "jev-latest")

    def broke(text):
        raise OutOfCredits("OpenAI", "no credit")

    results = ping.ping(
        {
            "jev": refused,
            "gpt": broke,
            "opus": lambda text: Scored(None, {}, "errored:unreadable"),
            "laya": lambda text: Scored(0.2 if text == ping.EASY else 0.8),
        }
    )
    assert [r["ok"] for r in results] == [False, False, False, True]
    assert results[0]["code"] == 12 and "TYPESAFE_API_KEY" in results[0]["detail"]
    assert results[1]["code"] == 6
    assert "errored:unreadable" in results[2]["detail"]
    assert "$" not in results[3]["detail"]  # laya is free


def test_ping_needs_yes_and_a_missing_key_is_a_fail_line(monkeypatch, capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["ping"])
    assert e.value.code == 2
    monkeypatch.delenv("TYPESAFE_API_KEY", raising=False)
    monkeypatch.setattr(cli, "load_env", lambda: None)
    monkeypatch.setattr(scorers, "paid", lambda name: pytest.fail("nothing may be asked"))
    assert cli.main(["ping", "--yes", "--only", "jev"]) == 12
    assert "FAIL jev" in capsys.readouterr().out


def test_ping_asks_each_paid_scorer_with_its_real_client(monkeypatch, capsys):
    monkeypatch.setenv("TYPESAFE_API_KEY", "k")
    monkeypatch.setenv("ANTHROPIC_API_KEY", "k")
    monkeypatch.setattr(cli, "load_env", lambda: None)
    asked = []

    def paid(name):
        asked.append(name)
        return SimpleNamespace(score_one=_fixed(0.1, 0.9))

    monkeypatch.setattr(scorers, "paid", paid)
    assert cli.main(["ping", "--yes", "--only", "jev,opus"]) == 0
    assert asked == ["jev", "opus"]
    out = capsys.readouterr().out
    assert "OK   jev" in out and "OK   opus" in out


def test_the_readiness_script_reads_key_names_only():
    text = (run.REPO_ROOT / "test_comparison.sh").read_text()
    assert 'compare ping --yes "$@"' in text
    for key in ("TYPESAFE_API_KEY", "ANTHROPIC_API_KEY", "OPENAI_API_KEY"):
        assert key in text
    assert "cat .env" not in text and "source .env" not in text and ". ./.env" not in text
