"""Decisions: which model each prompt goes to, in which order the settings apply, and the reasons."""

from __future__ import annotations

import pytest

from intelligent_model_router.config import ConfigError
from intelligent_model_router.engine import BAND_NAMES, FakeEngine, Score, band_for
from intelligent_model_router.policy import Policy

SURE = (0.02, 0.02, 0.92, 0.02, 0.02)  # complexity confidence about 0.76
UNSURE = (0.2, 0.2, 0.2, 0.2, 0.2)  # complexity confidence 0


def score(kind="debugging", complexity=0.5, type_confidence=0.9, probs=SURE, cut=False) -> Score:
    return Score(kind, type_confidence, complexity, complexity, band_for(complexity), cut, probs)


def policy(**settings) -> Policy:
    return Policy.from_settings(settings)


BALANCED = policy()  # haiku to 0.2, sonnet to 0.6, opus to 0.9, fable above


# ---- the tiers ----------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("complexity", "model"),
    [
        (0.0, "haiku"),
        (0.2, "haiku"),
        (0.21, "sonnet"),
        (0.6, "sonnet"),
        (0.61, "opus"),
        (0.9, "opus"),
        (0.91, "fable"),
        (1.0, "fable"),
    ],
)
def test_the_balanced_tiers(complexity, model):
    assert BALANCED.decide(score(complexity=complexity)).model == model


def test_the_reason_reads_as_a_sentence():
    d = BALANCED.decide(score("debugging", 0.71))
    assert d.reason == "debugging, 0.71 hard: between your 0.60 and 0.90 lines, so opus"
    assert (d.model, d.model_id, d.decided_by) == ("opus", "claude-opus-5-5", "tiers")
    assert BALANCED.decide(score(complexity=0.1)).reason.endswith("up to your 0.20 line, so haiku")
    assert BALANCED.decide(score(complexity=0.95)).reason.endswith("above your 0.90 line, so fable")


def test_every_score_the_engine_can_give_gets_a_model():
    for c in [i / 100 for i in range(101)]:
        assert BALANCED.decide(score(complexity=c)).model in ("haiku", "sonnet", "opus", "fable")


def test_tiers_written_as_lines():
    p = policy(tiers=[{"upto": 0.5, "model": "haiku"}, {"upto": 1, "model": "opus"}])
    assert [p.decide(score(complexity=c)).model for c in (0.5, 0.51)] == ["haiku", "opus"]


def test_one_tier_for_everything():
    d = policy(tiers=[{"share": 1, "model": "sonnet"}], types={}).decide(score(complexity=0.99))
    assert d.model == "sonnet" and "one tier for every level" in d.reason


# ---- types --------------------------------------------------------------------------------------


def test_a_type_that_is_always_one_model():
    p = policy(types={"creative": {"model": "haiku"}})
    d = p.decide(score("creative", 0.95))
    assert d.model == "haiku" and d.decided_by == "type"
    assert d.reason == "creative (0.90 sure): always haiku"


def test_at_least_lifts_and_at_most_caps():
    assert BALANCED.decide(score("security", 0.1)).model == "sonnet"  # the profile: security at least sonnet
    d = BALANCED.decide(score("security", 0.1))
    assert d.reason.endswith("security: never below sonnet, so sonnet") and d.decided_by == "type"
    p = policy(types={"conversation": {"max_model": "sonnet"}})
    assert p.decide(score("conversation", 0.99)).model == "sonnet"
    assert p.decide(score("conversation", 0.1)).model == "haiku"


def test_a_types_own_tiers():
    p = policy(
        types={"math_quant": {"tiers": [{"share": 0.5, "model": "sonnet"}, {"share": 0.5, "model": "fable"}]}}
    )
    d = p.decide(score("math_quant", 0.55))
    assert d.model == "fable" and "(its own tiers)" in d.reason


def test_a_type_setting_needs_the_model_to_be_sure_of_the_type():
    p = policy(types={"creative": {"model": "haiku"}}, type_min_confidence=0.6)
    d = p.decide(score("creative", 0.95, type_confidence=0.5))
    assert d.model == "fable" and d.decided_by == "tiers"
    note = [s for s in d.steps if not s.changed][0]
    assert note.why == "creative is only 0.50 sure, below your 0.60, so its own setting is not used"
    assert p.decide(score("creative", 0.95, type_confidence=0.6)).model == "haiku"


# ---- unsure -------------------------------------------------------------------------------------


def test_unsure_goes_one_tier_up():
    d = BALANCED.decide(score(complexity=0.5, probs=UNSURE))
    assert d.model == "opus" and d.unsure and d.decided_by == "unsure"
    assert d.reason.endswith("unsure of the level (0.00, below your 0.20), so one tier up: opus")


def test_unsure_in_the_top_tier_stays():
    d = BALANCED.decide(score(complexity=0.95, probs=UNSURE))
    assert d.model == "fable" and d.unsure and "already in the top tier" in d.steps[-1].why


def test_unsure_can_use_the_default_model_or_do_nothing():
    p = policy(unsure={"action": "default"}, default_model="opus")
    assert p.decide(score(complexity=0.1, probs=UNSURE)).model == "opus"
    p = policy(unsure={"action": "none"})
    d = p.decide(score(complexity=0.1, probs=UNSURE))
    assert d.model == "haiku" and d.unsure


def test_sure_enough_is_not_unsure():
    assert not BALANCED.decide(score(complexity=0.5)).unsure
    # the fake engine's answers are sure enough not to count as unsure
    assert not BALANCED.decide(FakeEngine().score("fix the navbar")).unsure


def test_unsure_with_no_probabilities_is_never_triggered():
    assert not BALANCED.decide(score(complexity=0.5, probs=())).unsure


def test_cut_prompts_go_up_only_when_asked():
    long = score(complexity=0.5, cut=True)
    assert BALANCED.decide(long).model == "sonnet"
    d = policy(unsure={"cut": True}).decide(long)
    assert d.model == "opus" and d.decided_by == "cut" and "too long to read whole" in d.reason


def test_unsure_then_the_type_cap_still_holds():
    p = policy(types={"conversation": {"max_model": "sonnet"}})
    assert p.decide(score("conversation", 0.5, probs=UNSURE)).model == "sonnet"


# ---- rules --------------------------------------------------------------------------------------


def test_a_rule_that_always_picks_a_model_wins_over_everything():
    p = policy(
        rules=[{"match": r"\bprod(uction)?\b", "model": "fable"}], types={"creative": {"model": "haiku"}}
    )
    d = p.decide(score("creative", 0.1), "deploy to Production now")
    assert d.model == "fable" and d.rule == 0 and d.decided_by == "rule"
    assert d.reason == "rule 1 ('\\bprod(uction)?\\b') matched: always fable"


def test_the_first_matching_rule_applies():
    p = policy(rules=[{"match": "deploy", "model": "opus"}, {"match": "deploy", "model": "haiku"}])
    assert p.decide(score(), "deploy").rule == 0


def test_a_rule_limit_beats_the_type_limit():
    p = policy(types={"security": {"min_model": "opus"}}, rules=[{"match": "readme", "max_model": "sonnet"}])
    d = p.decide(score("security", 0.1), "fix the README typo")
    assert d.model == "sonnet" and d.decided_by == "rule"
    assert [s.stage for s in d.steps if s.changed] == ["tiers", "type", "rule"]


def test_rules_need_text_and_apply_without_a_score():
    p = policy(rules=[{"match": "deploy", "min_model": "opus"}])
    assert p.decide(score(complexity=0.1)).model == "haiku"
    d = p.decide(None, "deploy it")
    assert d.model == "opus" and [s.stage for s in d.steps] == ["default", "rule"]


def test_no_score_uses_the_default_model():
    d = BALANCED.decide(None)
    assert d.model == "sonnet" and d.decided_by == "default" and d.score is None
    assert "the engine did not run" in d.reason


# ---- context and fallback -----------------------------------------------------------------------


def test_a_request_too_big_for_the_model_goes_to_one_that_fits():
    p = policy(models={"haiku": {"context": 200_000}})
    d = p.decide(score(complexity=0.1), context_tokens=300_000)
    assert d.model == "sonnet" and d.decided_by == "context"
    assert "300,000 tokens do not fit haiku's 200,000, so sonnet" in d.reason
    assert p.decide(score(complexity=0.1), context_tokens=200_000).model == "haiku"


def test_when_nothing_is_larger_the_request_is_sent_anyway():
    only_opus = {
        "tiers": [{"share": 1, "model": "opus"}],
        "types": {"security": None},
        "default_model": "opus",
    }
    p = policy(**only_opus, models={"opus": {"context": 1000}})
    assert p.ladder == ("opus",)
    d = p.decide(score(), context_tokens=5000)
    assert d.model == "opus" and "sending it anyway" in d.steps[-1].why


def test_a_smaller_model_that_fits_is_used_when_no_larger_one_does():
    p = policy(models={"fable": {"context": 1000}, "opus": {"context": 1000}})
    d = p.decide(score(complexity=0.95), context_tokens=5000)
    assert d.model == "sonnet" and "5,000 tokens do not fit fable's 1,000, so sonnet" in d.reason


def test_fable_falls_back_to_opus_when_it_is_not_available():
    d = BALANCED.decide(score(complexity=0.95), unavailable={"fable"})
    assert (d.model, d.fell_back_from, d.decided_by) == ("opus", "fable", "fallback")
    assert d.reason.endswith("fable is not available, so opus")


def test_unavailable_can_be_given_as_an_api_id():
    assert BALANCED.decide(score(complexity=0.95), unavailable={"claude-fable-5-2"}).model == "opus"


def test_fallbacks_follow_the_fallbacks_own_fallbacks():
    p = policy(fallbacks={"opus": ["sonnet"]})
    assert p.decide(score(complexity=0.95), unavailable={"fable", "opus"}).model == "sonnet"
    assert p.next_fallback("fable") == "opus"
    assert p.next_fallback("fable", tried=["opus"]) == "sonnet"
    assert p.next_fallback("fable", tried=["opus", "sonnet"]) is None


def test_fallback_loops_end():
    p = policy(fallbacks={"opus": ["fable"], "fable": ["opus"]})
    assert p.next_fallback("fable", tried=["opus"]) is None


def test_no_fallback_keeps_the_model_so_the_error_is_passed_on():
    p = policy(fallbacks={"fable": []})
    d = p.decide(score(complexity=0.95), unavailable={"fable"})
    assert d.model == "fable" and d.fell_back_from is None
    assert "has no fallback that is" in d.steps[-1].why


def test_a_model_that_is_available_is_not_moved():
    assert BALANCED.decide(score(complexity=0.95), unavailable={"opus"}).model == "fable"


# ---- the policy as a whole ----------------------------------------------------------------------


@pytest.mark.parametrize("profile", ["best-quality", "balanced", "save-money", "max-savings"])
def test_every_profile_routes_every_type_and_band(profile):
    p = policy(profile=profile)
    for kind in ("security", "creative", "debugging", "architecture_planning"):
        for c, band in zip((0.1, 0.3, 0.5, 0.7, 0.9), BAND_NAMES, strict=True):
            d = p.decide(score(kind, c))
            assert d.model in p.ladder and d.reason, (profile, kind, band)


def test_best_quality_keeps_security_and_architecture_on_opus_or_above():
    p = policy(profile="best-quality")
    assert p.decide(score("architecture_planning", 0.05)).model == "opus"
    assert p.decide(score("security", 0.05)).model == "opus"
    assert p.decide(score("debugging", 0.05)).model == "sonnet"


def test_save_money_never_uses_fable():
    p = policy(profile="save-money")
    assert all(p.decide(score(complexity=c / 20)).model != "fable" for c in range(21))


def test_invalid_settings_are_refused():
    with pytest.raises(ConfigError):
        policy(tiers=[{"share": 0.5, "model": "haiku"}])


def test_the_decision_as_plain_data():
    d = BALANCED.decide(score("debugging", 0.71), unavailable=())
    out = d.as_dict()
    assert out["model"] == "opus" and out["score"]["complexity_confidence"] == pytest.approx(0.7579, abs=1e-3)
    assert out["steps"][0] == {"stage": "tiers", "model": "opus", "why": d.reason, "changed": True}
