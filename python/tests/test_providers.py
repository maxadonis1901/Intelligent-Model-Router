"""The shipped GPT and Gemini models (data/providers.json)."""

from __future__ import annotations

import pytest

from intelligent_model_router.providers import EFFORTS, NAMES, provider
from intelligent_model_router.router import Router

LEVELS = ["haiku", "sonnet", "opus", "fable"]


@pytest.mark.parametrize("name", NAMES)
def test_every_level_has_a_model_with_a_price_and_they_get_dearer(name):
    company = provider(name)
    assert list(company.tiers) == LEVELS
    prices = [company.price(model) for model in company.tiers.values()]
    assert all(prices)
    for less, more in zip(prices, prices[1:], strict=False):
        assert less.input < more.input and less.output < more.output
    for model in company.models.values():
        assert set(model.efforts) <= set(EFFORTS)


def test_the_levels_are_the_routers_own():
    assert list(Router().policy.ladder) == LEVELS


def test_a_dated_id_and_a_resource_name_are_the_same_model():
    assert provider("openai").find("gpt-6-luna-2026-10-01").id == "gpt-6-luna"
    assert provider("gemini").find("models/gemini-helium").id == "gemini-helium"
    assert provider("openai").find("gpt-6") is None
    assert provider("openai").label_of("my-model") == "my-model"


def test_fit_effort():
    openai, gemini = provider("openai"), provider("gemini")
    assert openai.fit_effort("gpt-6.3-astra", "none") == "low"
    assert openai.fit_effort("gpt-6-luna", "none") == "none"
    assert gemini.fit_effort("gemini-4-carbon", "xhigh") == "high"
    assert gemini.fit_effort("gemini-3.6-flash", "xhigh") == "xhigh"  # what it takes is not known
    assert gemini.fit_effort("someone-elses", "xhigh") == "xhigh"
    assert openai.fit_effort("gpt-6-luna", "brand-new") == "brand-new"


def test_whose_api_a_host_is():
    assert provider("openai").owns("API.openai.com") and provider("openai").owns("chatgpt.com")
    assert not provider("openai").owns("127.0.0.1")
    assert provider("gemini").owns("generativelanguage.googleapis.com")


def test_an_unknown_company_is_an_error():
    with pytest.raises(ValueError, match="use one of openai, gemini"):
        provider("acme")
