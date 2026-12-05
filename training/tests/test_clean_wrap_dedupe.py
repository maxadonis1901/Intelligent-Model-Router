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


# --- secrets (real sessions with coding agents) --------------------------------------------------

# Made-up values in the real formats. None of these is a live credential.
SECRETS = {
    "private_key": "use this\n-----BEGIN OPENSSH PRIVATE KEY-----\nb3BlbnNzaC1rZXktdjEAAAAA\n-----END",
    "token": [
        "my key is sk-proj-Ab12Cd34Ef56Gh78Ij90Kl12Mn34Op56 please use it",
        "export ANTHROPIC_API_KEY=sk-ant-api03-Zx9Yw8Vu7Ts6Rq5Po4Nm3Lk2Ji1Hg0Fe",
        "push with ghp_0123456789abcdefghijABCDEFGHIJ012345",
        "github_pat_11ABCDEFG0aBcDeFgHiJkL_mNoPqRsTuVwXyZ0123456789",
        "login with hf_AbCdEfGhIjKlMnOpQrStUvWxYz01234567",
        "aws key AKIAIOSFODNN7EXAMPLE and the secret",
        "slack bot xoxb-123456789012-1234567890123-AbCdEfGhIjKlMnOpQrStUvWx",
        "maps key AIzaSyA1b2C3d4E5f6G7h8I9j0K1l2M3n4O5p6Q",
        "stripe sk_live_51H8abcDEFghiJKLmnoPQRstu",
        "jwt eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.dBjftJeZ4CVPmB92K27uhbUJU1p1r_wW1gFWFOEjXk",
    ],
    "bearer": 'curl -H "Authorization: Bearer 8f3a9c2e1b7d4f6a0c5e9b2d7f1a3c8e" https://api.x.io',
    "assignment": [
        "API_KEY=9f8e7d6c5b4a39281706f5e4d3c2b1a0",
        'password: "Tr0ub4dor&3xyzzy-horse"',
        "client_secret = 'q8Zr2LmN5pXv7TbY1cKd'",
        "DB_PASSWORD=hunter2hunter2!",
    ],
    "url_password": "connect to postgres://admin:s3cretPass@db.internal:5432/app and run the migration",
    "random": "the deploy key is 7hK9mPq2RxT5vWz8LbN4cJd6FgY1sAe3 for staging",
    "home_path": [
        "the file is at /Users/priya/projects/api/main.py",
        "see /home/tomasz/work/build.log",
        r"open C:\Users\Dana\Documents\report.docx",
    ],
}


@pytest.mark.parametrize(
    ("kind", "text"),
    [(k, t) for k, v in SECRETS.items() for t in ([v] if isinstance(v, str) else v)],
)
def test_secret_found(kind, text):
    assert clean.find_secret(text) == kind


@pytest.mark.parametrize(
    "text",
    [
        "fix the failing test in auth.py",
        "set OPENAI_API_KEY in your .env file and read it with os.environ['OPENAI_API_KEY']",
        "api_key = os.environ.get('API_KEY')",
        "password = getpass.getpass()",
        "token = request.headers.get('Authorization')",
        "API_KEY=<your key here>",
        "API_KEY=your_api_key_here",
        'password: "********"',
        "the key looks like sk-... and starts with sk-",
        "use `Authorization: Bearer <token>` in the header",
        "Authorization: Bearer $TOKEN",
        "clone https://github.com/psf/requests.git and open http://localhost:8080/admin",
        "ssh git@github.com:org/repo.git",
        "the script lives in /home/user/app and logs to /Users/username/Library/Logs",
        "/home/ubuntu/deploy.sh fails on the runner at /home/runner/work/repo",
        r"C:\Users\Public\Documents is shared",
        "The commit 9f8e7d6c5b4a39281706f5e4d3c2b1a09f8e7d6c broke the build",
        "sha256 d5a07dd3f6f303b907155c3a48378f2e22c3d5a07dd3f6f303b907155c3a4837 does not match",
        "why is token_count = max_tokens * batch_size_for_each_step wrong?",
        "rename handleUserAuthenticationCallbackFromProviderRedirect to onAuthCallback",
        "open https://example.com/home/dashboard and check src/home/index.tsx",
        "secret = os.getenv('APP_SECRET_2') or process.env.SECRET_V2",
        "skip the tests",
    ],
)
def test_no_false_secret(text):
    assert clean.find_secret(text) is None


def test_clean_drops_secrets_only_when_asked():
    text = SECRETS["home_path"][0]
    assert clean.clean(text) == (text, None)
    assert clean.clean(text, real_user=True) == (text, None)  # the personal-data rule is another rule
    assert clean.clean(text, secrets=True) == (None, "secret_home_path")
    assert clean.clean(SECRETS["token"][0], secrets=True) == (None, "secret_token")
    assert clean.clean("skip the tests", secrets=True) == ("skip the tests", None)
