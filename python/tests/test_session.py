"""A conversation: follow-ups keep the task's level, and the model is kept while its cache is worth more."""

from __future__ import annotations

import threading

import pytest

from intelligent_model_router import Router, Session, Workload, is_followup
from intelligent_model_router.engine import FakeEngine
from intelligent_model_router.models import Price
from intelligent_model_router.session import CACHE_TTL_SECONDS, prompt_cost, step_down_cost

HARD = "design the payment service"
SIMPLE = "rename the helper"
TRIVIAL = "what does ls do"
ANSWERS = {
    HARD: ("architecture_planning", 0.95),  # fable in the balanced profile
    "refactor the auth module": ("backend_logic", 0.75),  # opus
    SIMPLE: ("backend_logic", 0.3),  # sonnet
    TRIVIAL: ("devops_shell", 0.1),  # haiku
    "continue": ("conversation", 0.05),
    "now add tests": ("testing", 0.15),
    "what is a monad": ("conversation", 0.1),
    "release notes for prod": ("writing_editing", 0.1),
}


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


def make(settings: dict | None = None, **session) -> tuple[Session, Clock]:
    clock = Clock()
    router = Router(settings or {}, engine=FakeEngine(ANSWERS))
    return Session(router, clock=clock, **session), clock


# ---- follow-ups --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    "text",
    [
        "continue",
        "Continue.",
        "go on",
        "keep going please",
        "now add tests",
        "that didn't work",
        "it still fails",
        "what about the API?",
        "also handle the empty case",
        "ok do it",
        "thanks!",
        "yes",
        "👍",
        "?",
        "fix it",
        "please continue",
    ],
)
def test_followups_are_spotted(text):
    assert is_followup(text)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "   ",
        "write a parser for ISO dates",
        "what is a monad",
        "sort the list by date",  # "so" only as a whole word
        "nowhere in the docs is this explained",  # "now" only as a whole word
        "then " + "word " * 12,  # too long to be a follow-up
    ],
)
def test_new_asks_are_not_followups(text):
    assert not is_followup(text)


def test_a_followup_keeps_the_tasks_level():
    s, _ = make(step_down="always")  # no stickiness: only the follow-up rule can keep the model
    assert s.route(HARD).model == "fable"
    r = s.route("continue")
    assert r.model == "fable"
    assert r.followup
    assert r.reason.startswith("a follow-up, so it keeps the task's level (on its own: 0.05 trivial)")
    assert r.steps[0].stage == "followup"
    # The task stays the hard prompt: a second follow-up still keeps its level.
    assert s.route("now add tests").model == "fable"


def test_a_new_ask_is_routed_on_its_own():
    s, _ = make(step_down="always")
    s.route(HARD)
    r = s.route("what is a monad")
    assert (r.model, r.followup) == ("haiku", False)


def test_followups_can_be_turned_off():
    s, _ = make(step_down="always", followups=False)
    s.route(HARD)
    assert s.route("continue").model == "haiku"


def test_followups_off_in_the_config():
    s, _ = make({"session": {"followups": False}}, step_down="always")
    s.route(HARD)
    assert s.route("continue").model == "haiku"


def test_a_followup_harder_than_its_task_keeps_its_own_level():
    s, _ = make(step_down="always")
    s.route(TRIVIAL)
    r = s.route("now add tests")  # 0.15 against the task's 0.1
    assert not r.followup


def test_the_first_prompt_has_no_task_to_follow():
    s, _ = make(step_down="always")
    r = s.route("continue")
    assert (r.model, r.followup) == ("haiku", False)


# ---- moving between models ---------------------------------------------------------------------


def test_moving_up_is_always_allowed():
    s, _ = make()
    s.route(TRIVIAL, context_tokens=80_000)
    r = s.route(HARD)
    assert (r.model, r.kept) == ("fable", False)


def test_a_step_down_waits_while_the_cache_is_worth_more():
    s, _ = make()
    s.route("refactor the auth module", context_tokens=5_000)
    r = s.route(TRIVIAL, context_tokens=80_000)
    assert (r.model, r.kept, r.decided_by) == ("opus", True, "sticky")
    assert "stays on opus: with 80,000 tokens cached, haiku would cost more" in r.reason
    assert r.reason.startswith("devops shell, 0.10 trivial")  # what it would have been comes first


def test_a_step_down_happens_when_it_pays():
    s, _ = make()
    s.route("refactor the auth module")
    r = s.route(TRIVIAL)  # nothing cached: haiku is simply cheaper
    assert (r.model, r.kept) == ("haiku", False)
    assert "down from opus, which pays with nothing cached" in r.reason
    assert r.steps[-1].stage == "sticky"


def test_a_step_down_happens_after_a_long_pause():
    s, clock = make()
    s.route("refactor the auth module", context_tokens=5_000)
    assert s.route(TRIVIAL, context_tokens=80_000).model == "opus"
    clock.now += CACHE_TTL_SECONDS + 1  # opus's cache has expired: it would have to be written again
    r = s.route(TRIVIAL, context_tokens=80_000)
    assert (r.model, r.kept) == ("haiku", False)
    assert "nothing cached" in r.reason


def test_the_session_follows_the_cache_maths():
    table = make()[0].router.policy.table
    opus, haiku = table.get("opus").price, table.get("haiku").price
    assert opus is not None and haiku is not None
    for context in (0, 2_000, 10_000, 30_000, 80_000, 150_000):
        for warm in (True, False):
            s, clock = make()
            s.route("refactor the auth module")
            if not warm:
                clock.now += CACHE_TTL_SECONDS + 1
            r = s.route(TRIVIAL, context_tokens=context)
            pays = step_down_cost(opus, haiku, context, Workload(), warm=warm).pays
            assert (r.model == "haiku") == pays, (context, warm)


def test_never_step_down():
    s, _ = make(step_down="never")
    s.route("refactor the auth module")
    r = s.route(TRIVIAL)
    assert (r.model, r.kept) == ("opus", True)
    assert "never step down" in r.reason


def test_always_step_down():
    s, _ = make(step_down="always")
    s.route("refactor the auth module")
    assert s.route(TRIVIAL, context_tokens=150_000).model == "haiku"


def test_step_down_from_the_config_and_checked():
    s, _ = make({"session": {"step_down": "never"}})
    assert s.step_down == "never"
    with pytest.raises(ValueError, match="when_cheaper, never or always"):
        make(step_down="sometimes")


def test_a_rule_is_never_overridden_by_staying():
    s, _ = make({"rules": [{"match": "release notes", "model": "haiku"}]})
    s.route("refactor the auth module", context_tokens=80_000)
    r = s.route("release notes for prod", context_tokens=80_000)
    assert (r.model, r.kept) == ("haiku", False)


def test_a_types_limit_is_never_overridden_by_staying():
    s, _ = make({"types": {"devops_shell": {"max_model": "sonnet"}}})
    s.route("refactor the auth module", context_tokens=80_000)
    r = s.route(TRIVIAL, context_tokens=80_000)
    assert r.model in ("haiku", "sonnet")
    assert not r.kept


def test_an_unavailable_model_is_not_kept():
    s, _ = make()
    s.route("refactor the auth module", context_tokens=80_000)
    r = s.route(TRIVIAL, context_tokens=80_000, unavailable=["opus"])
    assert r.model == "haiku"


def test_the_cache_maths_needs_prices():
    s, _ = make(
        {
            "models": {"mine": {"id": "vendor/mine", "rank": 3.5}},  # no price given
            "rules": [{"match": "refactor", "model": "mine"}],
        }
    )
    assert s.route("refactor the auth module").model == "mine"
    r = s.route(TRIVIAL)
    assert (r.model, r.kept) == ("mine", True)
    assert "stays on mine: mine has no price" in r.reason


# ---- pin, clear, observe -----------------------------------------------------------------------


def test_other_companies_prices_decide_the_step_down():
    """The proxy's OpenAI and Gemini sides give the prices of the models that really answer."""
    levels = {"opus": Price(input=1, output=5), "haiku": Price(input=1, output=5)}  # nothing to save
    s, _ = make(prices=levels.get)
    s.route("refactor the auth module", context_tokens=5_000)
    r = s.route(TRIVIAL, context_tokens=80_000)
    assert (r.model, r.kept) == ("opus", True)

    levels["opus"] = Price(input=1000, output=5000)  # now staying is what costs
    s, _ = make(prices=levels.get)
    s.route("refactor the auth module", context_tokens=5_000)
    assert s.route(TRIVIAL, context_tokens=80_000).model == "haiku"


def test_one_unknown_price_falls_back_to_claudes_for_both():
    s, _ = make(prices={"haiku": Price(input=0.0001, output=0.0001)}.get)  # opus is not known
    s.route("refactor the auth module", context_tokens=5_000)
    assert s.route(TRIVIAL, context_tokens=80_000).model == "opus"  # as with Claude's own prices


def test_pin_and_unpin():
    s, _ = make()
    s.pin("haiku")
    r = s.route(HARD)
    assert (r.model, r.pinned, r.decided_by) == ("haiku", True, "pin")
    s.unpin()
    assert s.route(HARD).model == "fable"


def test_clear_starts_a_new_conversation():
    s, _ = make()
    s.route("refactor the auth module", context_tokens=80_000)
    s.clear()
    assert (s.model, s.task, s.context_tokens, s.prompts) == (None, None, 0, 0)
    assert s.route(TRIVIAL).model == "haiku"
    assert s.route("continue").model == "haiku"  # no task from before the clear


def test_observe_records_the_size_and_learns_the_workload():
    s, _ = make()
    s.route("refactor the auth module")
    for _ in range(10):
        s.observe({"input_tokens": 10, "cache_creation_input_tokens": 990, "cache_read_input_tokens": 40_000,
                   "output_tokens": 200})  # fmt: skip
    assert s.context_tokens == 41_200
    assert s.cache_warm
    before = s.workload
    s.route(TRIVIAL)
    assert s.workload.requests > before.requests  # 10 requests seen, 6 assumed
    assert s.workload.new_input < before.new_input  # 1,000 fresh tokens each, 2,000 assumed


def test_observe_tracks_the_model_that_answered():
    s, _ = make()
    s.route(HARD)
    s.observe({"input_tokens": 10, "output_tokens": 5}, model="claude-opus-5-5")
    assert s.model == "opus"


def test_the_cache_goes_cold():
    s, clock = make()
    assert not s.cache_warm
    s.route(TRIVIAL)
    assert s.cache_warm
    clock.now += CACHE_TTL_SECONDS
    assert not s.cache_warm


def test_session_from_the_router():
    router = Router({}, engine=FakeEngine(ANSWERS))
    with router.session(id="abc123", step_down="never") as s:
        r = s.route(HARD)
    assert (r.session, s.step_down, s.prompts) == ("abc123", "never", 1)
    assert "abc123" in repr(s)
    assert router.session().id != router.session().id


def test_a_session_is_safe_across_threads():
    s, _ = make()
    errors: list[BaseException] = []

    def work() -> None:
        try:
            for text in (HARD, "continue", TRIVIAL, SIMPLE):
                s.route(text, context_tokens=1_000)
        except BaseException as err:  # noqa: BLE001 - reported below
            errors.append(err)

    threads = [threading.Thread(target=work) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert s.prompts == 32


# ---- the cache maths ---------------------------------------------------------------------------

PRICE = Price(input=4, output=20, cache_read=0.2, cache_write=5)
CHEAP = Price(input=0.1, output=0.5, cache_read=0.01, cache_write=0.125)


def test_a_warm_cache_is_read_and_a_cold_one_written():
    work = Workload(requests=1, new_input=0, output=0)
    assert prompt_cost(PRICE, 100_000, work, warm=True) == pytest.approx(100_000 * 0.2 / 1e6)
    assert prompt_cost(PRICE, 100_000, work, warm=False) == pytest.approx(100_000 * 5 / 1e6)


def test_each_request_reads_what_the_one_before_wrote():
    work = Workload(requests=2, new_input=1_000, output=100)
    first = PRICE.cost(output_tokens=100, cache_read=0, cache_write=1_000)
    second = PRICE.cost(output_tokens=100, cache_read=1_100, cache_write=1_000)
    assert prompt_cost(PRICE, 0, work, warm=True) == pytest.approx(first + second)


def test_the_return_ticket_is_added_to_a_move():
    work = Workload(requests=1, new_input=0, output=0)
    cost = step_down_cost(PRICE, CHEAP, 10_000, work, warm=True)
    assert cost.stay == pytest.approx(10_000 * 0.2 / 1e6)
    assert cost.move == pytest.approx(10_000 * 0.125 / 1e6 + 10_000 * (5 - 0.2) / 1e6)
    assert not cost.pays


def test_with_nothing_cached_the_cheaper_model_pays():
    assert step_down_cost(PRICE, CHEAP, 0, Workload(), warm=False).pays
