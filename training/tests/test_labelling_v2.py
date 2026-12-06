"""Labelling v2: out-of-credits stops, rejected batches, batch-by-batch waves, finalize, smoke spread."""

import json
from types import SimpleNamespace as NS

import httpx2 as httpx  # the HTTP library the anthropic and openai SDKs use
import pytest

from imr_training.labelling.__main__ import main
from imr_training.labelling.anthropic_judge import AnthropicJudge
from imr_training.labelling.finalize import finalize, trainable
from imr_training.labelling.judge import FakeJudge, OutOfCredits, TransientError
from imr_training.labelling.openai_judge import OpenAIJudge, batch_failure
from imr_training.labelling.pipeline import BatchesRejected, Labeller, Prompt
from imr_training.labelling.run import progress_line, run_all
from imr_training.labelling.smoke import pick_smoke, spread_warnings
from imr_training.shared import type_names

TYPES = type_names()
BOTH = ["claude", "openai"]


def prompts(n):
    return [Prompt(f"imr-{i:04d}", f"prompt number {i} " * 3, TYPES[i % 23], "train") for i in range(n)]


def make(tmp_path, n=25, batch_size=5, max_in_flight=2, **fake):
    def labeller():
        judges = {
            name: FakeJudge(
                name,
                {"claude": "fake-a", "openai": "fake-b"}[name],
                tmp_path / "server",
                **fake.get(name, {}),
            )
            for name in BOTH
        }
        return Labeller(
            tmp_path / "labels",
            judges,
            prompts(n),
            cap=80.0,
            batch_size=batch_size,
            max_in_flight=max_in_flight,
            workers=2,
        )

    return labeller


def server(tmp_path, name):
    return FakeJudge(name, "x", tmp_path / "server").server_batches()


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


def test_openai_failed_batch_reports_the_reason():
    b = NS(
        status="failed",
        errors=NS(data=[NS(code="token_limit_exceeded", message="Enqueued token limit reached")]),
    )
    assert batch_failure(b) == "token_limit_exceeded: Enqueued token limit reached"
    assert batch_failure(NS(status="completed", errors=None)) is None
    assert batch_failure(NS(status="failed", errors=None)) == "failed with no reason given"


# ------------------------------------------------------------------ out of credits in the pipeline


def test_out_of_credits_stops_and_a_rerun_finishes_with_nothing_paid_twice(tmp_path, capsys):
    # claude can create 2 batches, then the account is empty
    new = make(tmp_path, max_in_flight=10, claude={"credits": 2})
    lab = new()
    with pytest.raises(OutOfCredits):
        lab.submit(BOTH)
    assert len(server(tmp_path, "claude")) == 2
    # the batch being created when credits ran out never reached the provider: dropped, not duplicated
    lab = make(tmp_path, max_in_flight=10)()  # topped up
    lab.submit(BOTH)
    lab.collect()
    assert lab.status()["judges"]["claude"]["valid"] == 25
    sent = [pid for b in server(tmp_path, "claude") for pid, _ in b["items"]]
    assert sorted(sent) == sorted(p.id for p in prompts(25))  # every prompt sent exactly once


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
    code = main(
        [
            "submit",
            "--prompt-version",
            "v3",
            "--fake",
            str(tmp_path / "server"),
            "--root",
            str(tmp_path / "labels"),
            "--prompts",
            str(f),
        ]
    )
    assert code == 6
    err = capsys.readouterr().err
    assert "Out of credits at openai" in err and "./start_labeling.sh again" in err


# ------------------------------------------------------------------ waves and rejected batches


def test_at_most_max_in_flight_batches_per_judge(tmp_path):
    lab = make(tmp_path)()  # 25 prompts, batches of 5: 5 batches per judge, 2 at a time
    assert len(lab.submit(BOTH)) == 4
    assert lab.live("claude") == 2 and lab.live("openai") == 2
    assert lab.submit(BOTH) == []  # full: nothing more until something finishes
    lab.collect()
    assert len(lab.submit(BOTH)) == 4
    p = lab.progress()["claude"]
    assert (p["done"], p["total"], p["valid"]) == (2, 5, 10)
    assert progress_line(lab).startswith("Claude 2/5 done, OpenAI 2/5 done, spent $")


def test_budget_check_covers_the_whole_run_not_one_wave(tmp_path):
    from imr_training.labelling.costs import BudgetExceeded

    lab = make(tmp_path, n=400, batch_size=20)()
    lab.cap = lab.estimate_usd("claude", lab.order, batch=True) * 1.5  # one judge fits, two do not
    with pytest.raises(BudgetExceeded):
        lab.submit(BOTH)
    assert server(tmp_path, "claude") == []


def test_rejected_batch_goes_out_again(tmp_path, capsys):
    lab = make(tmp_path, n=10, claude={"reject": {1}})()
    lab.submit(BOTH)
    assert lab.collect() == {"collected": 3, "rejected": 1}
    assert "rejected by the provider: token_limit_exceeded" in capsys.readouterr().out
    assert lab.status()["judges"]["claude"]["missing"] == 5
    lab.submit(BOTH)
    lab.collect()
    assert lab.status()["judges"]["claude"]["valid"] == 10
    assert lab.spent("claude") > 0 and lab.rejected_streak("claude") == 0


def test_two_rejections_in_a_row_stop(tmp_path):
    lab = make(tmp_path, n=10, claude={"reject": {1, 2}})()
    lab.submit(BOTH)
    with pytest.raises(BatchesRejected) as info:
        lab.collect()
    assert info.value.judge == "claude" and "token_limit" in info.value.reason
    # a rerun later resubmits those prompts; nothing was lost
    lab = make(tmp_path, n=10)()
    lab.submit(BOTH)
    lab.collect()
    assert lab.status()["judges"]["claude"]["valid"] == 10


def test_run_all_goes_wave_by_wave_to_the_end(tmp_path, capsys):
    lab = make(tmp_path, n=30, batch_size=5, max_in_flight=2, claude={"polls_to_end": 2})()
    out = run_all(lab, BOTH, poll=0, max_batches=None, sleep=lambda s: None)
    assert out["labels"]["ok"] == 30
    assert "Claude " in capsys.readouterr().out
    for name in BOTH:
        assert len(server(tmp_path, name)) == 6


# ------------------------------------------------------------------ finalize


def test_finalize_flattens_and_keeps_rows_whose_types_differ(tmp_path):
    lab = make(tmp_path, n=40, max_in_flight=10)()
    lab.submit(BOTH)
    lab.collect()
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
    lab = make(tmp_path, n=10, max_in_flight=1)()
    lab.submit(BOTH)
    lab.collect()
    out = finalize(lab, "claude", "openai", tmp_path / "l.jsonl", tmp_path / "r.md")
    assert out["rows"] == {"ok": 5, "pending": 5}


# ------------------------------------------------------------------ smoke sample and spread


def test_smoke_sample_spans_types_and_levels():
    ps = [
        Prompt(f"p{t}-{lv}-{k}", "x", t, "train", f"L{lv}")
        for t in TYPES[:23]
        for lv in range(1, 6)
        for k in range(3)
    ]
    chosen = pick_smoke(ps, 115, seed=1)
    assert len({(p.type_hint, p.level_hint) for p in chosen}) == 115


def test_spread_warnings():
    assert spread_warnings("a", [10, 30, 50, 70, 90, 20, 40, 60, 80, 95]) == []
    squeezed = spread_warnings("a", [50] * 8 + [10, 90])
    assert any("moderate" in w for w in squeezed)
    assert any("bands used" in w for w in spread_warnings("a", [45, 50, 55, 15]))


# ------------------------------------------------------------------ per-account caps and cached prefix


def test_openai_account_cap_stops_before_any_batch(tmp_path):
    from imr_training.labelling.costs import BudgetExceeded

    lab = make(tmp_path, n=40, batch_size=10)()
    lab.judge_caps = {"openai": lab.estimate_usd("openai", lab.order, batch=True) * 0.5}
    with pytest.raises(BudgetExceeded) as info:
        lab.submit(BOTH)
    assert "OPENAI_BUDGET_USD" in str(info.value)
    assert server(tmp_path, "claude") == [] and server(tmp_path, "openai") == []
    lab.judge_caps = {"openai": lab.estimate_usd("openai", lab.order, batch=True) * 1.1}
    assert lab.submit(BOTH)
    assert "OpenAI $0.00 of $" in progress_line(lab)


def test_cached_prefix_is_priced_assumed_then_measured(tmp_path):
    lab = make(tmp_path, n=250, batch_size=250, max_in_flight=1)()
    plain = lab.estimate_usd("openai", lab.order, batch=True)
    lab.judges["openai"].caches_prefix = True  # the fake counts 600 tokens around an empty prompt
    assert lab.prefix_tokens("openai") == 600
    factor, how = lab.prefix_factor("openai")
    assert factor == pytest.approx(0.75 * 0.1 + 0.25 * 1.25) and "assumed" in how
    assert lab.estimate_usd("openai", lab.order, batch=True) < plain
    lab.submit(["openai"])
    lab.collect(["openai"])
    # the fake's replies report no cache use at all, so the measured factor is the full price
    factor, how = lab.prefix_factor("openai")
    assert factor == pytest.approx(1.0) and "measured on 250" in how
