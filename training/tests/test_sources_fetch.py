"""Source registry, adapters' level rules, the per-source fetch cache, and the Stack Exchange row shape."""

from __future__ import annotations

import json
import random

import pytest

from imr_training.dataset import fetch, hf_more, hf_sources, hub, se_sources, sources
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


# --- gated datasets ------------------------------------------------------------------------------


class _FakeFS:
    def __init__(self, token=None):
        self.token = token


def _hub(monkeypatch, token):
    monkeypatch.setattr(hub, "HfFileSystem", _FakeFS)
    monkeypatch.setattr(hub, "_fs", None)
    monkeypatch.setattr(hub, "load_env", lambda: None)  # never the real .env in a test
    monkeypatch.delenv("HF_TOKEN", raising=False)
    if token:
        monkeypatch.setenv("HF_TOKEN", token)
    return hub


def test_gated_read_uses_the_token_and_other_reads_stay_anonymous(monkeypatch):
    hub = _hub(monkeypatch, " hf_made_up \n")
    anonymous = hub.fs()
    assert anonymous.token is False  # False, not None: None would pick up a token from the environment
    with hub.signed_in("org/gated"):
        assert hub.fs().token == "hf_made_up"
    assert hub.fs() is anonymous


def test_a_file_download_is_anonymous_too_except_inside_a_gated_read(monkeypatch):
    import huggingface_hub

    hub = _hub(monkeypatch, "hf_made_up")
    sent = []
    monkeypatch.setattr(huggingface_hub, "hf_hub_download", lambda *a, **kw: sent.append(kw["token"]) or "f")
    hub.download("org/public", "a.csv", "main")
    with hub.signed_in("org/gated"):
        hub.download("org/gated", "b.csv", "main")
    hub.download("org/public", "c.csv", "main")
    assert sent == [False, "hf_made_up", False]


def test_gated_read_without_a_token_says_what_to_do(monkeypatch):
    hub = _hub(monkeypatch, None)
    with pytest.raises(hub.GatedAccess) as e, hub.signed_in("org/gated"):
        pass
    message = str(e.value)
    assert "HF_TOKEN" in message and "https://huggingface.co/datasets/org/gated" in message


def test_gated_read_refused_says_what_to_do_and_never_shows_the_token(monkeypatch):
    hub = _hub(monkeypatch, "hf_made_up")
    with pytest.raises(hub.GatedAccess) as e, hub.signed_in("org/gated"):
        raise PermissionError("403 Forbidden for token hf_made_up")
    assert "accept" in str(e.value) and "hf_made_up" not in str(e.value)
    assert hub.fs().token is False  # the anonymous reader is back even after a failure
    with pytest.raises(ZeroDivisionError), hub.signed_in("org/gated"):
        raise ZeroDivisionError("any other error passes through untouched")


# ------------------------------------------------------------------ added pools


def test_short_asks_are_the_utterances_as_typed_spread_over_intents(monkeypatch):
    names = ["calendar", "oos", "todo_list"]
    files = {
        "train": [("what is on my calendar tomorrow", 0), ("asdf qwer", 1), ("add milk to my list", 2)]
        + [(f"am i free on day {i}", 0) for i in range(60)],
        "validation": [("what are my upcoming tasks", 2)],
        "test": [],
    }

    def table(repo, filename, columns=None, revision=None):
        assert (repo, revision) == ("clinc/clinc_oos", "main")
        return [{"text": t, "intent": i} for t, i in files[filename.split("/")[1].split("-")[0]]]

    monkeypatch.setattr(hf_more.hub, "table", table)
    monkeypatch.setattr(hf_more.hub, "label_names", lambda repo, filename, column, revision=None: names)
    out = hf_more.short_asks(random.Random(1))
    by_id = {r.source_id: r for r in out}
    # the same id and URL the classification source gives this utterance, so the build can tell
    assert by_id["train-0"].text == "what is on my calendar tomorrow"
    assert by_id["train-0"].source_url == "https://github.com/clinc/oos-eval"
    assert by_id["validation-0"].extra["stratum"] == "todo_list"
    assert "train-1" not in by_id  # out of scope: not an ask the assistant understands
    per_intent = {}
    for r in out:
        per_intent[r.extra["stratum"]] = per_intent.get(r.extra["stratum"], 0) + 1
    assert per_intent == {"calendar": hf_more.ASKS_PER_INTENT, "todo_list": 2}
    assert {(r.type_hint, r.level_hint) for r in out} == {("conversation", "L1")}
    again = hf_more.short_asks(random.Random(1))
    assert [r.source_id for r in again] == [r.source_id for r in out]


def test_label_names_come_from_the_file_itself(tmp_path, monkeypatch):
    import pyarrow as pa
    import pyarrow.parquet as pq

    features = {"info": {"features": {"intent": {"names": ["a", "b"]}, "text": {"dtype": "string"}}}}
    schema = pa.schema(
        [("text", pa.string()), ("intent", pa.int64())], metadata={"huggingface": json.dumps(features)}
    )
    path = tmp_path / "f.parquet"
    pq.write_table(pa.table({"text": ["x"], "intent": [1]}, schema=schema), path)
    monkeypatch.setattr(hub, "download", lambda repo, filename, revision=None: str(path))
    assert hub.label_names("org/set", "f.parquet", "intent") == ["a", "b"]
    with pytest.raises(KeyError):
        hub.label_names("org/set", "f.parquet", "text")


def test_pool_sources_are_marked_in_the_registry():
    by_key = sources.by_key()
    asks = by_key["clinc150-asks"]
    assert (asks.pool, asks.real_user, asks.scan_secrets) == ("short_ask", True, False)
    assert asks.licence == by_key["clinc150"].licence and asks.republish is True
    pools = {s.pool for s in sources.SOURCES}
    assert pools <= set(sources.POOLS) and "grid" in pools
    # a prompt from somebody's coding session is scanned for secrets before it can enter the dataset
    assert all(s.scan_secrets for s in sources.SOURCES if s.pool == "coding_agent")


def test_load_pool_carries_the_pool_and_the_secrets_flag(tmp_path, monkeypatch):
    from imr_training.dataset import build

    def one(key):
        return lambda rng: [Record(f"a prompt from {key}", "conversation", "L1", "", "1", "", "")]

    made = [
        sources.S("plain", "Plain", "https://example.org/p", "MIT", True, one("plain"), "conversation"),
        sources.S(
            "agents", "Agents", "https://example.org/a", "MIT", True, one("agents"), "conversation",
            pool="coding_agent", scan_secrets=True,
        ),
    ]  # fmt: skip
    monkeypatch.setattr(build, "SOURCES", made)
    for src in made:
        fetch.fetch_one(src, tmp_path)
    pool, missing = build.load_pool(tmp_path)
    extras = {r.source: r.extra for r in pool}
    assert not missing
    assert "pool" not in extras["plain"] and "scan_secrets" not in extras["plain"]
    assert extras["agents"]["pool"] == "coding_agent" and extras["agents"]["scan_secrets"] is True
