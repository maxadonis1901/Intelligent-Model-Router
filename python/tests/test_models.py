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


# ------------------------------------------------------------------- newer versions of a family


@pytest.mark.parametrize(
    ("model_id", "expected"),
    [
        ("claude-opus-5-5", ("opus", (5, 5))),
        ("claude-opus-6", ("opus", (6, 0))),
        ("claude-sonnet-5-6-20270115", ("sonnet", (5, 6))),
        ("claude-haiku-4-5-20251001", ("haiku", (4, 5))),
        ("claude-3-5-sonnet-20241022", None),  # the old naming: never newer than today's
        ("gpt-5", None),
        ("claude-opus-5-5[1m]", None),
    ],
)
def test_version_of(model_id, expected):
    from intelligent_model_router.models import version_of

    assert version_of(model_id) == expected


def test_only_a_later_version_of_the_same_family_is_newer():
    from intelligent_model_router.models import is_newer

    assert is_newer("claude-opus-5-6", "claude-opus-5-5")
    assert is_newer("claude-opus-6", "claude-opus-5-5")
    assert is_newer("claude-opus-5-10", "claude-opus-5-9")  # numbers, not text
    assert not is_newer("claude-opus-5-5", "claude-opus-5-5")
    assert not is_newer("claude-opus-5-4", "claude-opus-5-5")
    assert not is_newer("claude-sonnet-9", "claude-opus-5-5")
    assert not is_newer("claude-mythos-1", "claude-opus-5-5")


def test_a_newer_version_seen_answering_becomes_the_family_model():
    from intelligent_model_router.models import learn, seen

    assert learn("claude-opus-5-6", today="2027-01-10") == "opus"
    t = ModelTable.build()
    opus = t.get("opus")
    assert (opus.id, opus.label, opus.seen, opus.listed_id) == (
        "claude-opus-5-6",
        "Claude Opus 5.6",
        "2027-01-10",
        "claude-opus-5-5",
    )
    assert opus.rank == 3 and opus.effort == "high" and opus.price is not None  # the family's own
    assert t.get("claude-opus-5-6").name == "opus"
    assert t.get("sonnet").id == "claude-sonnet-5-5"  # other families stay as listed
    assert seen() == {"opus": {"id": "claude-opus-5-6", "seen": "2027-01-10"}}


def test_an_older_same_or_new_family_id_is_not_learned():
    from intelligent_model_router.models import learn, seen

    assert learn("claude-opus-5-5") is None
    assert learn("claude-opus-4-1-20250805") is None
    assert learn("claude-mythos-1") is None  # a new family comes with a library update
    assert learn("some-local-model") is None
    assert seen() == {}
    assert learn("claude-opus-6", today="2027-03-01") == "opus"
    assert learn("claude-opus-5-6") is None  # never steps back
    assert ModelTable.build().get("opus").id == "claude-opus-6"


def test_your_own_id_wins_over_a_version_seen():
    from intelligent_model_router.models import learn

    learn("claude-opus-5-6")
    opus = ModelTable.build({"opus": {"id": "claude-opus-5-5"}}).get("opus")
    assert (opus.id, opus.label, opus.seen) == ("claude-opus-5-5", "Claude Opus 5.5", None)
    # A change that does not name an id keeps the newer version.
    assert ModelTable.build({"opus": {"context": 200_000}}).get("opus").id == "claude-opus-5-6"


def test_a_learned_version_can_be_forgotten():
    from intelligent_model_router.models import forget, learn, seen, seen_path

    learn("claude-opus-5-6")
    learn("claude-haiku-5-6")
    assert forget("claude-opus-5-5") is None  # not the one learned
    assert forget("claude-opus-5-6") == "opus"
    assert set(seen()) == {"haiku"} and ModelTable.build().get("opus").id == "claude-opus-5-5"
    assert forget("claude-opus-5-6") is None and forget("some-local-model") is None
    assert [p.name for p in seen_path().parent.iterdir()] == [seen_path().name]  # no temp file left


def test_your_own_id_is_marked_as_yours():
    opus = ModelTable.build({"opus": {"id": "claude-opus-5-5"}}).get("opus")
    assert opus.own_id
    assert not ModelTable.build({"opus": {"context": 200_000}}).get("opus").own_id
    assert not ModelTable.build().get("opus").own_id


def test_a_list_that_catches_up_makes_the_seen_version_moot(monkeypatch):
    from intelligent_model_router import models

    models.learn("claude-opus-5-6")
    newer = {**models.bundled(), "models": {**models.bundled()["models"]}}
    newer["models"]["opus"] = {**newer["models"]["opus"], "id": "claude-opus-5-7", "label": "Claude Opus 5.7"}
    monkeypatch.setattr(models, "shipped", lambda env=None: newer)
    opus = ModelTable.build().get("opus")
    assert (opus.id, opus.seen) == ("claude-opus-5-7", None)


def test_a_broken_seen_file_is_ignored():
    from intelligent_model_router.models import seen, seen_path

    path = seen_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("{not json")
    assert seen() == {}
    path.write_text('{"opus": {"id": "gpt-9"}, "haiku": "x"}')
    assert seen() == {}
    assert ModelTable.build().get("opus").id == "claude-opus-5-5"


def test_family_of_an_id():
    t = ModelTable.build()
    assert t.family("claude-opus-9-1") == "opus"
    assert t.family("claude-mythos-1") is None
    assert t.family("gpt-5") is None
