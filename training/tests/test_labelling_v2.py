"""Labelling v2: provider errors, out of credits, finalize, the spread sample and the progress line."""

import json

import httpx2 as httpx  # the HTTP library the anthropic and openai SDKs use
import pytest

from imr_training.labelling.__main__ import main
from imr_training.labelling.anthropic_judge import AnthropicJudge
from imr_training.labelling.bakeoff.sample import pick_spread
from imr_training.labelling.finalize import finalize, trainable
from imr_training.labelling.judge import FakeJudge, OutOfCredits, TransientError
from imr_training.labelling.openai_judge import OpenAIJudge
from imr_training.labelling.pipeline import Labeller, Prompt
from imr_training.labelling.run import label_all, progress_lines
from imr_training.shared import type_names

TYPES = type_names()
BOTH = ["claude", "openai"]


def prompts(n):
    return [Prompt(f"imr-{i:04d}", f"prompt number {i} " * 3, TYPES[i % 23], "train") for i in range(n)]


def make(tmp_path, n=25, **fake):
    """A Labeller factory: each call is a fresh process, with fresh judges, on the same folder."""

    def labeller():
        judges = {
            name: FakeJudge(name, {"claude": "fake-a", "openai": "fake-b"}[name], **fake.get(name, {}))
            for name in BOTH
        }
        return Labeller(tmp_path / "labels", judges, prompts(n))

    return labeller


# ------------------------------------------------------------------ provider errors to OutOfCredits


def _response(status):
    return httpx.Response(status, request=httpx.Request("POST", "https://example.invalid/v1"))


def test_anthropic_billing_errors_become_out_of_credits():
    import anthropic

    judge = AnthropicJudge(client=object(), version="v3")
    body = {"type": "error", "error": {"type": "billing_error", "message": "Your credit balance is too low"}}

    def raise_(e):
        def fn():
            raise e

        return fn

    e402 = anthropic.APIStatusError("billing", response=_response(402), body=body)
    with pytest.raises(OutOfCredits) as info:
        judge._call(raise_(e402))
    assert info.value.provider == "Anthropic"
    low = anthropic.BadRequestError(
        "Your credit balance is too low to access the Anthropic API.", response=_response(400), body=body
    )
    with pytest.raises(OutOfCredits):
        judge._call(raise_(low))
    with pytest.raises(TransientError):
        judge._call(raise_(anthropic.RateLimitError("slow down", response=_response(429), body=None)))
    with pytest.raises(TransientError):
        judge._call(raise_(anthropic.APIStatusError("overloaded", response=_response(529), body=None)))
    with pytest.raises(anthropic.BadRequestError):
        judge._call(raise_(anthropic.BadRequestError("bad field", response=_response(400), body=None)))


def test_openai_insufficient_quota_is_out_of_credits_not_a_rate_limit():
    import openai

    judge = OpenAIJudge(client=object(), version="v3")

    def raise_(e):
        def fn():
            raise e

        return fn

    quota = openai.RateLimitError(
        "You exceeded your current quota",
        response=_response(429),
        body={"code": "insufficient_quota", "message": "quota", "type": "insufficient_quota"},
    )
    with pytest.raises(OutOfCredits) as info:
        judge._call(raise_(quota))
    assert info.value.provider == "OpenAI"
    busy = openai.RateLimitError(
        "Rate limit reached", response=_response(429), body={"code": "rate_limit_exceeded"}
    )
    with pytest.raises(TransientError):
        judge._call(raise_(busy))


# ------------------------------------------------------------------ out of credits in the loop


def test_out_of_credits_stops_and_a_rerun_finishes_with_nothing_paid_twice(tmp_path):
    lab = make(tmp_path, claude={"credits": 7})()
    with pytest.raises(OutOfCredits):
        label_all(lab, BOTH, poll=0)
    assert lab.status()["judges"]["claude"]["valid"] == 7  # every answer received was saved
    lab = make(tmp_path)()  # topped up
    label_all(lab, BOTH, poll=0)
    assert lab.status()["judges"]["claude"]["valid"] == 25
    claude = [row["prompt_id"] for row in lab.replies("claude")]
    assert sorted(claude) == sorted(p.id for p in prompts(25))  # every question paid for exactly once
    assert len(lab.judges["claude"].calls) == 18  # the rerun asked only the 18 still open


def test_cli_out_of_credits_exits_cleanly(tmp_path, capsys, monkeypatch):
    import imr_training.labelling.__main__ as cli

    real = cli.make_judges

    def poor(names, fake, version):
        judges = real(names, fake, version)
        judges["openai"].credits = 0
        return judges

    monkeypatch.setattr(cli, "make_judges", poor)
    f = tmp_path / "q.jsonl"
    f.write_text(
        "".join(
            json.dumps({"id": p.id, "text": p.text, "type_hint": p.type_hint, "split": "train"}) + "\n"
            for p in prompts(6)
        )
    )
    args = ["run", "--prompt-version", "v3", "--fake", str(tmp_path / "server"), "--prompts", str(f)]
    code = main([*args, "--root", str(tmp_path / "labels")])
    assert code == 6
    err = capsys.readouterr().err
    assert "Out of credits at openai" in err and "./start_labeling.sh again" in err
    claude = (tmp_path / "labels" / "replies" / "claude.jsonl").read_text().splitlines()
    assert len(claude) == 1  # the other judge's answer to the same question is kept


# ------------------------------------------------------------------ finalize


def test_finalize_flattens_and_keeps_rows_whose_types_differ(tmp_path):
    lab = make(tmp_path, n=40)()
    label_all(lab, BOTH, poll=0)
    labels, report = tmp_path / "out" / "labels.jsonl", tmp_path / "out" / "LABEL-REPORT.md"
    out = finalize(lab, "claude", "openai", labels, report)
    rows = [json.loads(x) for x in labels.open()]
    assert len(rows) == 40 and out["rows"] == {"ok": 40}
    for r in rows:
        assert r["raw_complexity"] == pytest.approx((r["complexity_a"] + r["complexity_b"]) / 200)
        assert 0 <= r["flat_a"] <= 1 and 0 <= r["flat_b"] <= 1 and 0 <= r["complexity"] <= 1
        assert r["type"] == (r["type_a"] if r["type_a"] == r["type_b"] else None)
        assert trainable(r)
    assert out["training_rows"] == 40
    assert out["type_rows"] == sum(r["type_a"] == r["type_b"] for r in rows)
    assert out["spread"] in ("PASS", "FAIL") and out["summary"][0].startswith("40 prompts")
    text = report.read_text()
    for part in ("# Label report", "**Spread: ", "types differ: teach complexity only", "Share of `other`"):
        assert part in text
    assert (lab.root / "labels.jsonl").exists()  # the run folder keeps the rows before flattening


def test_finalize_marks_unfinished_rows_pending(tmp_path):
    lab = make(tmp_path, n=10, openai={"credits": 5})()
    with pytest.raises(OutOfCredits):
        label_all(lab, BOTH, poll=0)
    out = finalize(lab, "claude", "openai", tmp_path / "l.jsonl", tmp_path / "r.md")
    assert out["rows"] == {"ok": 5, "pending": 5}


# ------------------------------------------------------------------ the spread sample


def test_the_spread_sample_spans_types_and_levels():
    ps = [
        Prompt(f"p{t}-{lv}-{k}", "x", t, "train", f"L{lv}")
        for t in TYPES[:23]
        for lv in range(1, 6)
        for k in range(3)
    ]
    chosen = pick_spread(ps, 115, seed=1)
    assert len({(p.type_hint, p.level_hint) for p in chosen}) == 115


# ------------------------------------------------------------------ what was spent, never a cap


def test_the_progress_lines_say_what_each_judge_has_spent(tmp_path, capsys):
    lab = make(tmp_path, n=40)()
    assert progress_lines({"": lab})[-1] == "spent $0.00 so far (Claude $0.00, OpenAI $0.00)"
    label_all(lab, BOTH, poll=0, save_every=10)
    out = capsys.readouterr().out
    assert out.count("questions done") == 5  # after 10, 20, 30 and 40, then the last line
    last = out.strip().splitlines()[-1]
    assert "40 of 40 questions done" in last and " of $" not in last and "cap" not in last
    claude, openai = lab.spent("claude"), lab.spent("openai")
    assert claude > 0 and f"Claude ${claude:.2f}" in last and f"OpenAI ${openai:.2f}" in last
    assert progress_lines({"": lab}) == ["40 of 40 questions done", last.split("done, ")[1]]
