"""The model list: names to ids, prices, and the order used for "at least" and "at most"."""

from __future__ import annotations

import pytest

from intelligent_model_router.models import ModelTable, Price


def test_the_shipped_models():
    t = ModelTable.build()
    assert t.names() == ["haiku", "sonnet", "opus", "fable"]
    assert [t.get(n).id for n in t.names()] == [
        "claude-haiku-5-5",
        "claude-sonnet-5-5",
        "claude-opus-5-5",
        "claude-fable-5-2",
    ]
    assert t.get("fable").effort == "xhigh" and t.get("haiku").effort == "medium"
    assert all(t.get(n).context == 1_000_000 for n in t.names())


def test_an_unknown_name_is_used_as_the_id():
    info = ModelTable.build().get("claude-something-new")
    assert (info.id, info.known, info.rank) == ("claude-something-new", False, None)


def test_a_model_can_be_found_by_its_id():
    assert ModelTable.build().get("claude-opus-5-5").name == "opus"


def test_overrides_change_fields_and_add_or_remove_models():
    t = ModelTable.build(
        {"opus": {"context": 200_000}, "mine": {"id": "vendor/mine", "rank": 0}, "fable": None}
    )
    assert t.get("opus").context == 200_000 and t.get("opus").id == "claude-opus-5-5"
    assert t.names() == ["mine", "haiku", "sonnet", "opus"]
    assert "fable" not in t and not t.get("fable").known


def test_an_incomplete_entry_is_refused():
    with pytest.raises(ValueError, match="needs an 'id'"):
        ModelTable.build({"mine": {"rank": 1}})
    with pytest.raises(ValueError, match="needs both 'input' and 'output'"):
        ModelTable.build({"mine": {"id": "x", "price": {"input": 1}}})


@pytest.mark.parametrize(
    ("tiers", "others", "expected"),
    [
        (["haiku", "sonnet", "opus"], ["fable"], ("haiku", "sonnet", "opus", "fable")),
        (["sonnet", "fable"], ["opus", "haiku"], ("haiku", "sonnet", "opus", "fable")),
        (["local", "opus"], ["sonnet"], ("local", "sonnet", "opus")),
        (["haiku"], ["unranked"], ("haiku",)),
        (["haiku", "haiku"], [], ("haiku",)),
    ],
)
def test_ladder(tiers, others, expected):
    assert ModelTable.build().ladder(tiers, others) == expected


def test_cost_of_a_request():
    p = ModelTable.build().get("opus").price
    assert p is not None
    # 10k uncached input, 2k output, 50k read from cache, 5k written to cache
    expected = (10_000 * 4 + 2_000 * 20 + 50_000 * 0.2 + 5_000 * 5) / 1e6
    assert p.cost(10_000, 2_000, 50_000, 5_000) == pytest.approx(expected)


def test_haiku_costs_more_above_100k_tokens():
    p = ModelTable.build().get("haiku").price
    assert p is not None
    assert p.cost(input_tokens=100_000) == pytest.approx(0.01)
    assert p.cost(input_tokens=100_001) == pytest.approx(100_001 * 0.5 / 1e6)
    # cached tokens count towards the prompt's length
    assert p.cost(input_tokens=1_000, cache_read=150_000) == pytest.approx(
        (1_000 * 0.5 + 150_000 * 0.05) / 1e6
    )


def test_missing_cache_prices_fall_back_to_the_input_price():
    p = Price.read({"input": 1, "output": 2})
    assert p.cost(cache_read=1_000_000, cache_write=1_000_000) == pytest.approx(2)
