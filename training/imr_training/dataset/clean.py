"""Cleaning rules for dataset prompts (docs/SPEC.md, Step 1, "Clean").

English only, at most 6,000 characters keeping the start and the end, no empty prompts, and for
real-user sources no rows with obvious personal data. Everything here is pure and deterministic.
"""

from __future__ import annotations

import html
import re
from html.parser import HTMLParser

MAX_CHARS = 6000
CUT_MARKER = "\n[...]\n"

# Common English function words. Prose is usually 35-50% these; other languages share almost none.
_STOPWORDS = frozenset(
    [
        "a",
        "about",
        "above",
        "after",
        "again",
        "all",
        "also",
        "am",
        "an",
        "and",
        "any",
        "are",
        "as",
        "at",
        "be",
        "because",
        "been",
        "before",
        "being",
        "below",
        "between",
        "both",
        "but",
        "by",
        "can",
        "could",
        "did",
        "do",
        "does",
        "doing",
        "down",
        "during",
        "each",
        "few",
        "for",
        "from",
        "further",
        "had",
        "has",
        "have",
        "having",
        "he",
        "her",
        "here",
        "hers",
        "him",
        "his",
        "how",
        "i",
        "if",
        "in",
        "into",
        "is",
        "it",
        "its",
        "itself",
        "just",
        "me",
        "more",
        "most",
        "my",
        "no",
        "nor",
        "not",
        "now",
        "of",
        "off",
        "on",
        "once",
        "only",
        "or",
        "other",
        "our",
        "out",
        "over",
        "own",
        "same",
        "she",
        "should",
        "so",
        "some",
        "such",
        "than",
        "that",
        "the",
        "their",
        "them",
        "then",
        "there",
        "these",
        "they",
        "this",
        "those",
        "through",
        "to",
        "too",
        "under",
        "until",
        "up",
        "very",
        "was",
        "we",
        "were",
        "what",
        "when",
        "where",
        "which",
        "while",
        "who",
        "whom",
        "why",
        "will",
        "with",
        "would",
        "you",
        "your",
        "yours",
        "please",
        "using",
        "use",
        "want",
        "need",
        "get",
        "make",
        "write",
    ]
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


def clean(text: str | None, *, real_user: bool = False) -> tuple[str | None, str | None]:
    """Return (cleaned text, None) or (None, reason it was dropped)."""
    if text is None:
        return None, "empty"
    text = normalise_whitespace(text)
    if not text:
        return None, "empty"
    if not is_english(text):
        return None, "not_english"
    if real_user and has_personal_data(text):
        return None, "personal_data"
    return cap_length(text), None
