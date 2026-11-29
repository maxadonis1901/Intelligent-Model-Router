"""Source registry, adapters' level rules, the per-source fetch cache, and the Stack Exchange row shape."""

from __future__ import annotations

import json
import random

import pytest

from imr_training.dataset import fetch, hf_sources, se_sources, sources
from imr_training.dataset.record import LEVELS, Record
from imr_training.shared import grid_types


def test_registry_keys_unique_and_complete():
    keys = [s.key for s in sources.SOURCES]
    assert len(keys) == len(set(keys))
    for s in sources.SOURCES:
        assert s.licence and s.url.startswith("https://"), s.key
        assert set(s.types) <= set(grid_types()), s.key
        assert isinstance(s.republish, bool), s.key


def test_excluded_list_has_reasons_and_the_brief_exclusions():
    names = " ".join(n for n, _ in sources.EXCLUDED)
    assert "LMSYS" in names and "MATH" in names and "GPQA" in names
    assert all(why for _, why in sources.EXCLUDED)
    used = " ".join(s.name for s in sources.SOURCES)
    assert "LMSYS" not in used and "competition_math" not in used


@pytest.mark.parametrize(
    "sql,level",
    [
        ("SELECT name FROM singer", "L1"),
        ("SELECT name FROM singer ORDER BY age", "L2"),
        ("SELECT a FROM t JOIN u ON t.id = u.id JOIN v ON v.id = u.id GROUP BY a", "L3"),
        ("SELECT a FROM t WHERE x IN (SELECT x FROM u)", "L3"),
        ("SELECT a FROM t JOIN u ON t.id = u.id WHERE x IN (SELECT x FROM v)", "L4"),
    ],
)
def test_spider_level(sql, level):
    assert hf_sources._spider_level(sql) == level


def test_cap_keeps_at_most_n_per_cell_and_is_seeded():
    recs = [hf_sources.rec(f"p{i}", "math_quant", "L1" if i % 2 else "L2", i) for i in range(50)]
    a = hf_sources.cap(recs, random.Random(1), 10)
    b = hf_sources.cap(recs, random.Random(1), 10)
    assert [r.text for r in a] == [r.text for r in b]
    assert sorted(r.level_hint for r in a) == ["L1"] * 10 + ["L2"] * 10


def test_writingprompts_detokenise():
    assert hf_sources._detok("You ca n't go home , he said .<newline>Then ``what '' ?") == (
        'You can\'t go home, he said. Then "what"?'
    )


def test_list_parses_strings():
    assert hf_sources._list('["a", "b"]') == ["a", "b"]
    assert hf_sources._list("['a']") == ["a"]
    assert hf_sources._list("not a list") == []


def test_stack_overflow_typer():
    assert se_sources.so_typer({"css", "flexbox"}, "Center a div") == "frontend_ui"
    assert se_sources.so_typer({"postgresql"}, "Slow join") == "data_sql"
    assert se_sources.so_typer({"bash"}, "Loop over files") == "devops_shell"
    assert se_sources.so_typer({"python"}, "TypeError: 'NoneType' object is not iterable") == "debugging"
    assert se_sources.so_typer({"python"}, "Fastest way to merge two sorted lists") == "backend_logic"
    assert se_sources.so_typer({"excel"}, "Pivot tables") is None


def test_site_levels_are_valid_levels():
    rng = random.Random(0)
    tagsets = [
        set(),
        {"beginner"},
        {"kubernetes"},
        {"abstract-algebra"},
        {"self-study"},
        {"riddle"},
        {"bash"},
    ]
    for site in se_sources.SITES:
        for _ in range(30):
            tags = rng.choice(tagsets)
            score = rng.randint(-2, 150)
            row = {"Title": "x" * rng.randint(5, 120), "ClosedDate": None}
            assert site.level(tags, score, row) in LEVELS, site.site


def test_math_se_levels_follow_tags():
    assert se_sources.mathse({"arithmetic"}, 3, {}) == "L1"
    assert se_sources.mathse({"trigonometry"}, 3, {}) == "L2"
    assert se_sources.mathse({"calculus"}, 3, {}) == "L3"
    assert se_sources.mathse({"group-theory"}, 3, {}) == "L4"
    assert se_sources.mathse({"group-theory"}, 80, {}) == "L5"


def test_wildchat_type_rules():
    assert se_sources.wildchat_type("Write a short story about a lighthouse keeper") == "creative"
    assert se_sources.wildchat_type("Rewrite this email to sound more polite: ...") == "writing_editing"
    assert se_sources.wildchat_type("hi how are you today") == "conversation"
    assert se_sources.wildchat_type("def f(x):\n    return x") is None


def test_stack_exchange_rows_keep_id_url_and_author(monkeypatch):
    rows = [
        {
            "Id": 11,
            "PostTypeId": 1,
            "Tags": "<bash><grep>",
            "Score": 2,
            "Title": "Grep two words",
            "ClosedDate": None,
            "OwnerUserId": 7,
            "UserDisplayName": None,
            "OwnerDisplayName": "ana",
            "ContentLicense": "CC BY-SA 4.0",
        },
        {
            "Id": 12,
            "PostTypeId": 1,
            "Tags": "<kernel>",
            "Score": 30,
            "Title": "Closed one",
            "ClosedDate": "2020-01-01",
            "OwnerUserId": 8,
            "ContentLicense": "CC BY-SA 4.0",
        },
    ]
    site = se_sources.Site("unix.stackexchange.com", 1, se_sources._const("devops_shell"), se_sources.unix)
    monkeypatch.setattr(se_sources.Site, "paths", lambda self: ["p"])
    monkeypatch.setattr(se_sources.hub, "scan", lambda paths, cols: iter(rows))

    def add_body(chosen, cols):
        for r in chosen:
            r["Body"] = "<p>How do I grep for <code>foo</code> and <code>bar</code> on one line?</p>"
        return chosen

    monkeypatch.setattr(se_sources.hub, "read_columns", add_body)
    out = se_sources.stack_exchange_site(site, random.Random(0))
    assert len(out) == 1  # the closed question is dropped
    r = out[0]
    assert r.source_id == "unix.stackexchange.com:11"
    assert r.source_url == "https://unix.stackexchange.com/q/11"
    assert r.extra["question_id"] == 11
    assert r.extra["author"] == "ana"
    assert r.extra["author_url"] == "https://unix.stackexchange.com/users/7"
    assert r.extra["content_licence"] == "CC BY-SA 4.0"
    assert r.text.startswith("Grep two words\n\n") and "<p>" not in r.text
    assert (r.type_hint, r.level_hint) == ("devops_shell", "L2")


def _fake_source(calls: list) -> sources.Source:
    def fetch_fn(rng):
        calls.append(1)
        return [
            Record(
                text=f"q{i}",
                type_hint="reasoning",
                level_hint="L2",
                source="",
                source_id=str(i),
                source_url="u",
                licence="",
            )
            for i in (1, 2, 2)
        ]

    return sources.Source("fake", "Fake", "https://example.org", "MIT", False, fetch_fn, ("reasoning",))


def test_fetch_caches_and_rerun_skips(tmp_path):
    calls: list = []
    src = _fake_source(calls)
    info = fetch.fetch_one(src, tmp_path)
    assert info["records"] == 2  # duplicate source ids collapse
    assert fetch.is_done(src, tmp_path)
    again = fetch.fetch_one(src, tmp_path)
    assert again.get("skipped") and len(calls) == 1
    recs = fetch.load(src, tmp_path)
    assert {r.source for r in recs} == {"fake"} and all(r.licence == "MIT" for r in recs)
    assert all(r.id.startswith("imr-") for r in recs)
    fetch.fetch_one(src, tmp_path, force=True)
    assert len(calls) == 2


def test_fetch_version_bump_refetches(tmp_path):
    calls: list = []
    src = _fake_source(calls)
    fetch.fetch_one(src, tmp_path)
    src.version = 2
    assert not fetch.is_done(src, tmp_path)
    fetch.fetch_one(src, tmp_path)
    assert len(calls) == 2
    assert json.loads((tmp_path / "fake.done.json").read_text())["version"] == 2


def test_unfinished_fetch_is_not_done(tmp_path):
    src = _fake_source([])
    (tmp_path / "fake.jsonl").write_text("")
    assert not fetch.is_done(src, tmp_path)


def test_paragraphs_start_and_end_on_paragraph_edges():
    doc = "\n".join(f"Paragraph {i} has some words in it." for i in range(40))
    piece = hf_sources.paragraphs(doc, 50, 300)
    assert piece.startswith("Paragraph ") and piece.endswith("in it.")
    assert len(piece) <= 300
    flat = ". ".join(f"Sentence {i} is here" for i in range(60)) + "."
    piece = hf_sources.paragraphs(flat, 40, 200)
    assert piece.startswith("Sentence ") and piece.endswith(".")


def test_numina_numbering_and_apps_navigation_are_removed():
    for raw in ("Example 6. Let $a$ be", "Example 2, find $x$", "Problem 3.1: Let $a$ be", "Task 4) Let $a$"):
        assert not hf_sources.NUMBERING.sub("", raw, count=1).startswith(("Example", "Problem", "Task"))
    assert hf_sources.NUMBERING.sub("", "Examples of groups", count=1) == "Examples of groups"
    text = "Do the thing.\n< PREVIOUS KATA NEXT KATA >\nMore."
    assert "KATA" not in hf_sources.APPS_NAV.sub("", text)


def test_weak_sources_stay_out():
    keys = {s.key for s in sources.SOURCES}
    assert not keys & {"snips", "massive", "instruction-poems"}
