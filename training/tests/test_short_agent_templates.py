import random
from collections import Counter

from imr_training import shared
from imr_training.dataset import short_agent, templates


def test_at_least_150_hand_written_phrasings():
    phrasings = short_agent.all_phrasings()
    assert len(phrasings) >= 150
    assert len({text for _, text, _, _ in phrasings}) == len(phrasings)


def test_group_hints_are_valid():
    types = set(shared.type_names())
    for _, _, type_hint, level_hint in short_agent.all_phrasings():
        assert type_hint in types
        assert level_hint in shared.levels()


def test_generate_600_distinct_short_prompts():
    recs = short_agent.generate(600, random.Random(1))
    assert len(recs) == 600
    assert len({r.text.lower() for r in recs}) == 600
    assert len({r.id for r in recs}) == 600
    # every phrasing appears verbatim at least once
    texts = {r.text for r in recs}
    assert all(text in texts for _, text, _, _ in short_agent.all_phrasings())
    # variants are spread: no phrasing dominates
    per_group = Counter(r.extra["group"] for r in recs)
    assert max(per_group.values()) <= 8
    assert all(len(r.text) < 80 for r in recs)
    assert all(r.synthetic for r in recs)


def test_generate_is_seeded():
    a = [r.text for r in short_agent.generate(600, random.Random(7))]
    b = [r.text for r in short_agent.generate(600, random.Random(7))]
    assert a == b


def test_templates_fill_every_frontend_level():
    for level in shared.levels():
        recs = templates.generate("frontend_ui", level, 40, random.Random(level))
        assert len(recs) == 40
        assert all(r.synthetic and r.level_hint == level and r.type_hint == "frontend_ui" for r in recs)
        assert len({r.text for r in recs}) == 40
        assert not any("{" in r.text for r in recs)


def test_templates_respect_exclude_and_unknown_type():
    first = templates.generate("frontend_ui", "L2", 10, random.Random(0))
    more = templates.generate("frontend_ui", "L2", 10, random.Random(0), exclude={r.text for r in first})
    assert not {r.text for r in first} & {r.text for r in more}
    assert templates.generate("creative", "L2", 10, random.Random(0)) == []


def test_short_prompts_all_survive_exact_dedupe():
    import random

    from imr_training.dataset import short_agent
    from imr_training.dataset.dedupe import exact_key

    recs = short_agent.generate(600, random.Random("20261125:short-agent"))
    assert len({exact_key(r.text) for r in recs}) == 600
