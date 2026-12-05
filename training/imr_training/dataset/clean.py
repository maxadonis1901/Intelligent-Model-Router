"""Cleaning rules for dataset prompts (docs/SPEC.md, Step 1, "Clean").

English only (translation prompts excepted), at most 6,000 characters keeping the start and the end,
no empty prompts, and for real-user sources no rows with obvious personal data. Prompts from real
sessions with coding agents are also dropped when they hold a secret: a key, a token, a password or
a home folder that names its owner. Everything here is pure and deterministic.
"""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser

MAX_CHARS = 6000
CUT_MARKER = "\n[...]\n"

# Common English function words. Prose is usually 35-50% these; other languages share almost none.
_STOPWORDS = frozenset(
    """
    a about above after again all also am an and any are as at be because been before being below
    between both but by can could did do does doing down during each few for from further had has
    have having he her here hers him his how i if in into is it its itself just me more most my no
    nor not now of off on once only or other our out over own same she should so some such than that
    the their them then there these they this those through to too under until up very was we were
    what when where which while who whom why will with would you your yours please using use want
    need get make write
    """.split()  # noqa: SIM905
)
_WORD = re.compile(r"[A-Za-z]+(?:'[a-z]+)?")
_LETTER = re.compile(r"[^\W\d_]", re.UNICODE)
_FENCED = re.compile(r"```.*?```", re.S)
_INDENTED = re.compile(r"(?m)^(?: {4}|\t).*$")

_EMAIL = re.compile(r"\b[A-Za-z0-9._%+-]+@([A-Za-z0-9-]+\.)+[A-Za-z]{2,}\b")
_DOC_EMAIL_DOMAINS = re.compile(r"@(?:[\w-]+\.)*(?:example\.(?:com|org|net)|test|localhost|invalid)\b", re.I)
_PHONE = re.compile(r"(?<![\w.])(?:\+\d{1,3}[\s.-]?)?(?:\(\d{3}\)\s?|\d{3}[\s.-])\d{3}[\s.-]\d{4}(?![\w.])")
_SSN = re.compile(r"(?<!\d)\d{3}-\d{2}-\d{4}(?!\d)")
_CARD = re.compile(r"(?<!\d)(?:\d{4}[ -]){3}\d{4}(?!\d)")

# Secrets. A matching prompt is dropped, never edited, so these lean towards catching too much.
_PRIVATE_KEY = re.compile(r"-----BEGIN (?:[A-Z0-9]+ )*PRIVATE KEY")
_TOKEN = re.compile(
    r"""(?x)(?<![A-Za-z0-9])(?:
      sk-(?=[A-Za-z0-9_-]*\d)[A-Za-z0-9_-]{20,}                        # OpenAI, Anthropic, OpenRouter
    | [spr]k_(?:live|test)_[A-Za-z0-9]{16,}                            # Stripe
    | gh[pousr]_[A-Za-z0-9]{30,}                                       # GitHub
    | github_pat_[A-Za-z0-9_]{30,}
    | glpat-[A-Za-z0-9_-]{20,}                                         # GitLab
    | hf_[A-Za-z0-9]{30,}                                              # Hugging Face
    | (?:gsk|r8|npm)_[A-Za-z0-9]{30,}                                  # Groq, Replicate, npm
    | xai-[A-Za-z0-9]{30,}
    | pypi-[A-Za-z0-9_-]{40,}
    | A[KS]IA[0-9A-Z]{16}                                              # AWS access key id
    | xox[abeoprs]-[A-Za-z0-9-]{20,}                                   # Slack
    | AIza[0-9A-Za-z_-]{35}                                            # Google
    | shp(?:at|ca|pa|ss)_[A-Za-z0-9]{30,}                              # Shopify
    | dop_v1_[a-f0-9]{40,}                                             # DigitalOcean
    | SG\.[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,}                       # SendGrid
    | \d{8,10}:AA[A-Za-z0-9_-]{32,}                                    # Telegram bot
    | eyJ[A-Za-z0-9_-]{8,}\.eyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}    # JSON web token
    )"""
)
_BEARER = re.compile(r"(?i)\bbearer\s+([A-Za-z0-9._~+/=-]{20,})")
_URL_PASSWORD = re.compile(r"\b[a-z][a-z0-9+.-]*://[^\s/:@]+:([^\s/@]+)@[^\s/]")
_ASSIGNED = re.compile(
    r"""(?ix)(?:api[_-]?key|secret(?:[_-]?key)?|access[_-]?key|private[_-]?key|token|passwd|password|pwd)
    \s*[:=]\s*["']?([^\s"']{8,})"""
)
# 32 or more letters and digits in one run: what a key with no known prefix looks like
_RANDOM = re.compile(r"(?<![A-Za-z0-9])[A-Za-z0-9]{32,}(?![A-Za-z0-9])")
_HOME = re.compile(r"(?:(?<![\w.-])/(?:Users|home)/|\b[A-Za-z]:\\Users\\)([A-Za-z0-9._-]+)")
# Account names that say nothing about a person: documentation placeholders and service accounts
_ANYONE = frozenset(
    """
    user users username yourname your_username your-username name me you shared public default guest
    admin administrator root ubuntu debian centos ec2-user opc pi runner runneradmin vagrant docker
    app node vscode codespace gitpod coder dev developer jovyan circleci travis jenkins deploy git
    www www-data project projects workspace work sandbox agent claude
    """.split()  # noqa: SIM905
)
_PLACEHOLDER = re.compile(
    r"(?i)your|example|placeholder|changeme|redacted|xxx|environ|getenv|process\.env"
    r"|\*\*\*|\.\.\.|[<>${}()\[\]%]"
)


def _mixed(value: str) -> bool:
    """Letters and digits together, as in a generated credential."""
    return any(c.isdigit() for c in value) and any(c.isalpha() for c in value)


def _looks_real(value: str) -> bool:
    """A value that could be a real credential and not a placeholder or a lookup in code."""
    return _mixed(value) and not _PLACEHOLDER.search(value)


def _looks_random(value: str) -> bool:
    """Upper case, lower case and digits together. A lower-case hex digest (a commit, a sha256) is not."""
    return _mixed(value) and value != value.lower() and value != value.upper()


def normalise_whitespace(text: str) -> str:
    """Unify newlines, strip trailing spaces, collapse 3+ blank lines, trim the ends."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace(" ", " ")
    text = re.sub(r"[ \t]+\n", "\n", text)
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


def cap_length(text: str, max_chars: int = MAX_CHARS) -> str:
    """Cap at max_chars, keeping the start and the end joined by a visible marker."""
    if len(text) <= max_chars:
        return text
    keep = max_chars - len(CUT_MARKER)
    head = keep // 2
    tail = keep - head
    return text[:head].rstrip() + CUT_MARKER + text[-tail:].lstrip()


def _prose(text: str) -> str:
    return _INDENTED.sub(" ", _FENCED.sub(" ", text))


def is_english(text: str) -> bool:
    """Cheap English check on the prose part (code blocks are ignored).

    Rejects text whose letters are mostly non-Latin, and longer prose with almost no English
    function words. Short prompts ("fix it", "continue") pass if their letters are Latin.
    """
    prose = _prose(text)
    letters = _LETTER.findall(prose)
    if not letters:
        return False
    latin = sum(1 for ch in letters if ch.isascii())
    if latin / len(letters) < 0.9:
        return False
    words = [w.lower() for w in _WORD.findall(prose)]
    if len(words) < 8:
        return True
    return sum(1 for w in words if w in _STOPWORDS) / len(words) >= 0.12


def has_personal_data(text: str) -> bool:
    """Obvious personal data: real-looking emails, phone numbers, SSNs, card numbers."""
    for m in _EMAIL.finditer(text):
        if not _DOC_EMAIL_DOMAINS.search(m.group(0)):
            return True
    return bool(_PHONE.search(text) or _SSN.search(text) or _CARD.search(text))


def find_secret(text: str) -> str | None:
    """The kind of secret in the text, or None.

    Kinds: private_key, token (a provider's key format), bearer, url_password, assignment
    (`API_KEY=...`, `password: ...`), random (a long random-looking string) and home_path (a home
    folder that names its owner).
    """
    if _PRIVATE_KEY.search(text):
        return "private_key"
    if _TOKEN.search(text):
        return "token"
    if any(_looks_real(m.group(1)) for m in _BEARER.finditer(text)):
        return "bearer"
    if any(not _PLACEHOLDER.search(m.group(1)) for m in _URL_PASSWORD.finditer(text)):
        return "url_password"
    if any(_looks_real(m.group(1)) for m in _ASSIGNED.finditer(text)):
        return "assignment"
    if any(_looks_random(m.group(0)) for m in _RANDOM.finditer(text)):
        return "random"
    if any(m.group(1).lower() not in _ANYONE for m in _HOME.finditer(text)):
        return "home_path"
    return None


class _HTMLToText(HTMLParser):
    """Stack Exchange bodies are HTML: keep code blocks fenced, list items and paragraphs."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.out: list[str] = []
        self.in_pre = 0

    def handle_starttag(self, tag, attrs):
        if tag == "pre":
            self.in_pre += 1
            self.out.append("\n```\n")
        elif tag == "code" and not self.in_pre:
            self.out.append("`")
        elif tag in ("p", "div", "br", "blockquote", "h1", "h2", "h3", "h4", "tr"):
            self.out.append("\n")
        elif tag == "li":
            self.out.append("\n- ")

    def handle_endtag(self, tag):
        if tag == "pre":
            self.in_pre = max(0, self.in_pre - 1)
            self.out.append("\n```\n")
        elif tag == "code" and not self.in_pre:
            self.out.append("`")
        elif tag in ("p", "div", "blockquote", "h1", "h2", "h3", "h4", "ul", "ol", "table"):
            self.out.append("\n")

    def handle_data(self, data):
        self.out.append(data)


def html_to_text(markup: str) -> str:
    parser = _HTMLToText()
    parser.feed(markup)
    parser.close()
    return normalise_whitespace(html.unescape("".join(parser.out)))


def clean(
    text: str | None, *, real_user: bool = False, any_language: bool = False, secrets: bool = False
) -> tuple[str | None, str | None]:
    """Return (cleaned text, None) or (None, reason it was dropped).

    `any_language` skips the English check, for translation prompts that carry foreign text.
    `secrets` drops a prompt that holds a secret, with the reason `secret_<kind>`; the whole text is
    checked, before the length cap.
    """
    if text is None:
        return None, "empty"
    text = normalise_whitespace(text)
    if not text:
        return None, "empty"
    if secrets and (kind := find_secret(text)):
        return None, f"secret_{kind}"
    if not any_language and not is_english(text):
        return None, "not_english"
    if real_user and has_personal_data(text):
        return None, "personal_data"
    return cap_length(text), None
