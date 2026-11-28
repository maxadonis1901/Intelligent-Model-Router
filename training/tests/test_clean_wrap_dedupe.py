import random

import pytest

from imr_training.dataset import clean, dedupe, wrap
from imr_training.dataset.record import Record, make_id

# --- cleaning -------------------------------------------------------------------------------


def test_cap_keeps_start_and_end():
    text = "START " + "x" * 10_000 + " END"
    out = clean.cap_length(text)
    assert len(out) <= clean.MAX_CHARS
    assert out.startswith("START")
    assert out.endswith("END")
    assert clean.CUT_MARKER in out


def test_cap_leaves_short_text_alone():
    assert clean.cap_length("hello") == "hello"


def test_whitespace_normalised():
    assert clean.normalise_whitespace("  a  \r\n\r\n\r\n\r\nb c \n") == "a\n\nb c"


@pytest.mark.parametrize(
    "text",
    [
        "fix it",
        "continue",
        "How do I center a div horizontally and vertically using flexbox in a parent container?",
        "Why does my query return duplicate rows when I join the orders table with the customers table?",
        "Explain this code:\n```\nfor (int i = 0; i < n; i++) { x[i] = y[i] * 2; }\n```",
    ],
)
def test_english_accepted(text):
    assert clean.is_english(text)


@pytest.mark.parametrize(
    "text",
    [
        "Как сделать так, чтобы программа работала быстрее на больших массивах данных?",
        "如何在Python中读取一个大文件而不占用太多内存？",
        "Wie kann ich in meinem Programm die Daten aus der Datenbank schneller laden und verarbeiten?",
        "",
        "12345 678",
    ],
)
def test_non_english_rejected(text):
    assert not clean.is_english(text)


@pytest.mark.parametrize(
    "text",
    [
        "Contact me at jane.doe@gmail.com for details",
        "Call me on (415) 555-0134 tomorrow",
        "My SSN is 123-45-6789",
        "card 4111 1111 1111 1111",
    ],
)
def test_personal_data_found(text):
    assert clean.has_personal_data(text)


@pytest.mark.parametrize(
    "text",
    [
        "Send it to user@example.com in the test",
        "Compute 3.14159 * 2 and then 1000000 / 7",
        "The year 2024 had 366 days",
    ],
)
def test_no_false_personal_data(text):
    assert not clean.has_personal_data(text)


def test_clean_reasons():
    assert clean.clean(None) == (None, "empty")
    assert clean.clean("   \n ") == (None, "empty")
    assert clean.clean("Привет, как дела у тебя сегодня?")[1] == "not_english"
    text = "Please email me at bob.smith@company.io about the contract renewal"
    assert clean.clean(text, real_user=True) == (None, "personal_data")
    assert clean.clean(text, real_user=False)[1] is None


def test_html_to_text_keeps_code_fenced():
    out = clean.html_to_text("<p>Why does <code>x</code> fail?</p><pre><code>a = 1 &lt; 2\n</code></pre>")
    assert "Why does `x` fail?" in out
    assert "```\na = 1 < 2" in out


# --- wrapping -------------------------------------------------------------------------------


def test_wrap_is_seeded_and_contains_content():
    a = [wrap.wrap("explain_code", "def f(): pass", random.Random(1)) for _ in range(3)]
    b = [wrap.wrap("explain_code", "def f(): pass", random.Random(1)) for _ in range(3)]
    assert a == b
    assert all("def f(): pass" in x for x in a)


def test_wrap_uses_several_phrasings():
    rng = random.Random(0)
    outs = {wrap.wrap("summarise", "text", rng) for _ in range(200)}
    assert len(outs) == len(wrap.PHRASINGS["summarise"])


def test_every_kind_has_several_phrasings():
    for kind, phrasings in wrap.PHRASINGS.items():
        assert len(phrasings) >= 3, kind


def test_translate_fills_language():
    out = wrap.wrap("translate", "Good morning", random.Random(3))
    assert any(lang in out for lang in wrap.LANGUAGES)


def test_multiple_choice_lists_options():
    out = wrap.multiple_choice("What is 2+2?", ["3", "4", "5"], random.Random(0))
    assert "A. 3\nB. 4\nC. 5" in out


def test_unknown_kind_raises():
    with pytest.raises(KeyError):
        wrap.wrap("nope", "x", random.Random(0))


# --- dedupe ---------------------------------------------------------------------------------

BASE = (
    "I have a React component that fetches a list of users from an API and renders them in a table. "
    "When the list is long the page becomes slow and scrolling stutters badly on mobile devices. "
    "How can I virtualise the table so only the visible rows are rendered?"
)


def test_exact_duplicates_ignore_case_and_punctuation():
    keep, stats = dedupe.dedupe(["Hello, world!", "hello world", "Something else entirely"], near=False)
    assert keep == [0, 2]
    assert stats["exact"] == 1


def test_near_duplicate_dropped_and_first_kept():
    near_copy = BASE.replace("badly", "terribly")
    keep, stats = dedupe.dedupe([BASE, near_copy, "Write a haiku about autumn leaves falling in the rain."])
    assert keep == [0, 2]
    assert stats["near"] == 1


def test_different_texts_kept():
    other = (
        "My Postgres query that joins orders and invoices takes forty seconds. The plan shows a "
        "sequential scan on invoices even though there is an index on customer_id. Why?"
    )
    keep, _ = dedupe.dedupe([BASE, other])
    assert keep == [0, 1]


def test_exempt_skips_near_check_but_not_exact():
    keep, _ = dedupe.dedupe(
        ["fix it please now", "fix it please now!", "fix it now please"], exempt=[0, 1, 2]
    )
    assert keep == [0, 2]


def test_signature_is_deterministic():
    assert (dedupe.signature(BASE) == dedupe.signature(BASE)).all()


# --- record ---------------------------------------------------------------------------------


def test_record_id_is_stable_and_level_checked():
    r = Record("t", "debugging", "L3", "src", "42", "u", "MIT")
    assert r.id == make_id("src", "42")
    assert r.id.startswith("imr-")
    with pytest.raises(ValueError):
        Record("t", "debugging", "L9", "src", "42", "u", "MIT")
    assert "extra" not in r.to_row(with_extra=False)


def test_translation_prompts_skip_the_english_check():
    text = (
        "Traduis en anglais : les membres de l'Assemblée galloise ont peur de passer pour des marionnettes."
    )
    assert clean.clean(text)[1] == "not_english"
    assert clean.clean(text, any_language=True)[0] == text
