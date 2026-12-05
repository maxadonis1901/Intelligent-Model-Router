"""Request shapes and result parsing of the real judges, with stand-in clients (no network)."""

import json
from types import SimpleNamespace as NS

import pytest

from imr_training.labelling.anthropic_judge import AnthropicJudge
from imr_training.labelling.openai_judge import OpenAIJudge, reply_from_batch_line
from imr_training.labelling.prompt import system_prompt, user_message


def test_claude_request_has_no_sampling_and_no_thinking():
    p = AnthropicJudge(client=object(), version="v3").params("hello")
    assert p["model"] == "claude-sonnet-5-5"
    assert p["max_tokens"] == 24
    assert p["thinking"] == {"type": "between_tools"}
    assert p["system"] == [
        {"type": "text", "text": system_prompt("v3"), "cache_control": {"type": "ephemeral"}}
    ]
    assert p["messages"] == [{"role": "user", "content": user_message("hello")}]
    assert not {"temperature", "top_p", "top_k"} & set(p)


def _claude_result(kind, pid, text=None):
    if kind == "succeeded":
        msg = NS(
            content=[NS(type="text", text=text)],
            usage=NS(
                input_tokens=700, output_tokens=5, cache_creation_input_tokens=0, cache_read_input_tokens=0
            ),
        )
        result = NS(type=kind, message=msg)
    elif kind == "errored":
        result = NS(type=kind, error=NS(error=NS(type="overloaded_error")))
    else:
        result = NS(type=kind)
    return NS(custom_id=pid, result=result, model_dump=lambda mode=None: {"custom_id": pid, "type": kind})


def test_claude_batch_results():
    rows = [
        _claude_result("succeeded", "imr-1", "debugging,64"),
        _claude_result("errored", "imr-2"),
        _claude_result("expired", "imr-3"),
    ]
    client = NS(messages=NS(batches=NS(results=lambda batch_id: iter(rows))))
    out = list(AnthropicJudge(client=client, version="v3").batch_results("msgbatch_1"))
    assert (out[0].text, out[0].usage["input_tokens"], out[0].error) == ("debugging,64", 700, None)
    assert out[1].error == "errored:overloaded_error" and out[1].ran
    assert out[2].error == "expired" and not out[2].ran


def test_openai_request_body():
    j = OpenAIJudge(client=object(), version="v3")
    b = j.body("hello")
    assert b["model"] == "gpt-6.2-sol"
    assert b["reasoning"] == {"effort": "low"}
    # the system prompt is the first developer message, cached up to an explicit breakpoint; top-level
    # instructions would be billed uncached on every request (GPT-6.2)
    assert "instructions" not in b
    dev, user = b["input"]
    assert dev["role"] == "developer" and dev["content"] == [
        {"type": "input_text", "text": system_prompt("v3"), "prompt_cache_breakpoint": {"mode": "explicit"}}
    ]
    assert user == {"role": "user", "content": [{"type": "input_text", "text": user_message("hello")}]}
    assert b["prompt_cache_options"] == {"mode": "explicit"}
    assert b["text"] == {"verbosity": "low"}
    assert b["store"] is False
    assert not {"temperature", "top_p"} & set(b)
    lines = [json.loads(x) for x in j.batch_file([("imr-1", "a"), ("imr-2", "b")]).decode().splitlines()]
    assert [x["custom_id"] for x in lines] == ["imr-1", "imr-2"]
    assert all(x["method"] == "POST" and x["url"] == "/v1/responses" for x in lines)


def test_openai_batch_lines():
    ok = {
        "custom_id": "imr-1",
        "response": {
            "status_code": 200,
            "body": {
                "status": "completed",
                "output": [
                    {"type": "reasoning", "summary": []},
                    {"type": "message", "content": [{"type": "output_text", "text": "math_quant,30"}]},
                ],
                "usage": {"input_tokens": 650, "output_tokens": 40},
            },
        },
        "error": None,
    }
    r = reply_from_batch_line(ok)
    assert (r.text, r.error) == ("math_quant,30", None)
    assert r.usage == {
        "input_tokens": 650,
        "cache_read_input_tokens": 0,
        "cache_creation_input_tokens": 0,
        "output_tokens": 40,
    }

    cut = json.loads(json.dumps(ok))
    cut["response"]["body"] |= {"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"}}
    cut["response"]["body"]["output"] = [{"type": "reasoning", "summary": []}]
    r = reply_from_batch_line(cut)
    assert r.error == "errored:max_output_tokens" and r.usage["output_tokens"] == 40 and r.ran

    expired = {
        "custom_id": "imr-3",
        "response": None,
        "error": {"code": "batch_expired", "message": "This request could not be executed..."},
    }
    assert reply_from_batch_line(expired).error == "expired" and not reply_from_batch_line(expired).ran


def test_openai_find_batch_by_metadata():
    batches = [
        NS(id="batch_a", metadata={"imr_local_id": "x"}),
        NS(id="batch_b", metadata={"imr_local_id": "y"}),
    ]
    client = NS(batches=NS(list=lambda limit: iter(batches)))
    j = OpenAIJudge(client=client, version="v3")
    assert j.find_batch("y", 0, 10, set()) == "batch_b"
    assert j.find_batch("y", 0, 10, {"batch_b"}) is None
    assert j.find_batch("z", 0, 10, set()) is None


def test_openai_usage_splits_cache_reads_and_writes_out_of_input():
    from imr_training.labelling.costs import reply_cost
    from imr_training.labelling.openai_judge import _usage

    u = _usage(
        {
            "input_tokens": 1500,
            "input_tokens_details": {"cached_tokens": 1100, "cache_write_tokens": 0},
            "output_tokens": 90,
            "output_tokens_details": {"reasoning_tokens": 84},
        }
    )
    assert u == {
        "input_tokens": 400,
        "cache_read_input_tokens": 1100,
        "cache_creation_input_tokens": 0,
        "output_tokens": 90,
        "reasoning_tokens": 84,
    }
    # batch: $1/M input, $0.05/M cached, $5/M output
    assert reply_cost(u, "gpt-6.2-sol", batch=True) == pytest.approx((400 * 1 + 1100 * 0.05 + 90 * 5) / 1e6)
    w = _usage(
        {"input_tokens": 1500, "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 1100}}
    )
    assert (w["input_tokens"], w["cache_creation_input_tokens"]) == (400, 1100)


def test_openai_reasoning_effort_from_env(monkeypatch):
    monkeypatch.delenv("OPENAI_REASONING_EFFORT", raising=False)
    assert OpenAIJudge(client=object(), version="v3").body("x")["reasoning"] == {"effort": "low"}
    monkeypatch.setenv("OPENAI_REASONING_EFFORT", "minimal")
    assert OpenAIJudge(client=object(), version="v3").body("x")["reasoning"] == {"effort": "minimal"}


def test_openai_count_tokens_sends_the_same_input():
    seen = {}

    def count(**kw):
        seen.update(kw)
        return NS(input_tokens=1234)

    client = NS(responses=NS(input_tokens=NS(count=count)))
    j = OpenAIJudge(client=client, version="v3")
    assert j.count_tokens("hi") == 1234
    assert seen["input"] == j.body("hi")["input"] and "instructions" not in seen
