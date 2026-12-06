"""Request shapes and result parsing of the real judges, with stand-in clients (no network)."""

import json
from types import SimpleNamespace as NS

import pytest

from imr_training.labelling.anthropic_judge import AnthropicJudge
from imr_training.labelling.openai_judge import OpenAIJudge, reply_from_body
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


def test_claude_reply_from_the_messages_api():
    msg = NS(
        content=[NS(type="thinking", text="no"), NS(type="text", text="debugging,64")],
        usage=NS(
            input_tokens=700, output_tokens=5, cache_creation_input_tokens=0, cache_read_input_tokens=600
        ),
        model_dump=lambda mode=None: {"id": "msg_1"},
    )
    sent = []
    client = NS(messages=NS(create=lambda **params: sent.append(params) or msg))
    judge = AnthropicJudge(client=client, version="v3")
    r = judge.label_one("imr-1", "hello")
    assert (r.prompt_id, r.text, r.error, r.raw) == ("imr-1", "debugging,64", None, {"id": "msg_1"})
    assert r.usage == {
        "input_tokens": 700,
        "output_tokens": 5,
        "cache_creation_input_tokens": 0,
        "cache_read_input_tokens": 600,
    }
    assert sent == [judge.params("hello")]  # one call to the normal API, nothing else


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


def test_openai_reply_from_the_responses_api():
    ok = {
        "status": "completed",
        "output": [
            {"type": "reasoning", "summary": []},
            {"type": "message", "content": [{"type": "output_text", "text": "math_quant,30"}]},
        ],
        "usage": {"input_tokens": 650, "output_tokens": 40},
    }
    sent = []
    resp = NS(model_dump=lambda mode=None: ok)
    client = NS(responses=NS(create=lambda **body: sent.append(body) or resp))
    j = OpenAIJudge(client=client, version="v3")
    r = j.label_one("imr-1", "hello")
    assert (r.prompt_id, r.text, r.error) == ("imr-1", "math_quant,30", None)
    assert r.usage == {
        "input_tokens": 650,
        "cache_read_input_tokens": 0,
        "cache_creation_input_tokens": 0,
        "output_tokens": 40,
    }
    assert sent == [j.body("hello")]  # one call to the normal API, nothing else

    cut = json.loads(json.dumps(ok))
    cut |= {"status": "incomplete", "incomplete_details": {"reason": "max_output_tokens"}}
    cut["output"] = [{"type": "reasoning", "summary": []}]
    r = reply_from_body("imr-1", cut, cut)
    assert r.error == "errored:max_output_tokens" and r.text == "" and r.usage["output_tokens"] == 40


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
    # normal API: $2/M input, $0.10/M cached, $10/M output
    assert reply_cost(u, "gpt-6.2-sol") == pytest.approx((400 * 2 + 1100 * 0.1 + 90 * 10) / 1e6)
    w = _usage(
        {"input_tokens": 1500, "input_tokens_details": {"cached_tokens": 0, "cache_write_tokens": 1100}}
    )
    assert (w["input_tokens"], w["cache_creation_input_tokens"]) == (400, 1100)


def test_openai_reasoning_effort_from_env(monkeypatch):
    monkeypatch.delenv("OPENAI_REASONING_EFFORT", raising=False)
    assert OpenAIJudge(client=object(), version="v3").body("x")["reasoning"] == {"effort": "low"}
    monkeypatch.setenv("OPENAI_REASONING_EFFORT", "minimal")
    assert OpenAIJudge(client=object(), version="v3").body("x")["reasoning"] == {"effort": "minimal"}
