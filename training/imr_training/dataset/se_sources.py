"""Real questions from Stack Exchange, and real first turns from WildChat (docs/SPEC.md, Step 1).

Both are read in two passes: the cheap columns of every row first, then the question body (or the
conversation) only for the rows chosen. Stack Exchange rows keep the question id, URL and author.
"""

from __future__ import annotations

import random
import re
from collections import defaultdict
from collections.abc import Callable
from dataclasses import dataclass

from . import hub
from .clean import html_to_text
from .hf_sources import rec

SE_REPO = "HuggingFaceTB/stackexchange_2025_md"
SE_CHEAP = [
    "Id",
    "PostTypeId",
    "Tags",
    "Score",
    "Title",
    "ClosedDate",
    "AnswerCount",
    "AcceptedAnswerId",
    "OwnerUserId",
    "OwnerDisplayName",
    "UserDisplayName",
    "ContentLicense",
]
PER_CELL = 700  # questions kept per (type, level) per site before cleaning


def tags_of(raw: str | None) -> set[str]:
    return set(re.findall(r"<([^>]+)>", raw or "")) or set((raw or "").replace("|", " ").split())


def has(tags: set[str], *words: str) -> bool:
    return any(t == w or t.startswith(w + "-") for t in tags for w in words)


Level = Callable[[set[str], int, dict], str]
Typer = Callable[[set[str], str], "str | None"]


@dataclass
class Site:
    site: str
    read: int  # how many shards to read (the biggest sites are sampled)
    typer: Typer
    level: Level
    tag_override: bool = True  # testing, security and ML tags move a question to those types

    def paths(self) -> list[str]:
        """One listing per site (cheap); the first `read` shards in name order."""
        listing = sorted(
            p for p in hub.fs().ls(f"datasets/{SE_REPO}/{self.site}", detail=False) if p.endswith(".parquet")
        )
        return listing[: self.read]


def _const(t: str) -> Typer:
    return lambda tags, title: t


# ---------------------------------------------------------------- level heuristics, one per site


def serverfault(tags, s, r):
    if has(tags, "high-availability", "bgp", "kubernetes", "ceph", "cluster", "load-balancing") or s >= 20:
        return "L4"
    return "L2" if s <= 1 and len(r["Title"]) < 60 else "L3"


def unix(tags, s, r):
    if has(tags, "kernel", "filesystems", "performance", "security", "systemd", "selinux") or s >= 20:
        return "L4"
    if has(tags, "bash", "shell", "shell-script", "grep", "sed", "awk", "find") and s < 5:
        return "L2"
    return "L3"


def devops(tags, s, r):
    return "L4" if s >= 10 or has(tags, "kubernetes", "terraform") and s >= 3 else "L2" if s <= 0 else "L3"


def askubuntu(tags, s, r):
    if has(tags, "command-line", "bash", "files", "apt") and s < 3:
        return "L1"
    return "L3" if has(tags, "networking", "kernel", "server", "systemd", "grub2") or s >= 15 else "L2"


def softeng(tags, s, r):
    if s >= 100 or has(tags, "theory", "type-systems", "formal-methods"):
        return "L5"
    if (
        has(
            tags,
            "architecture",
            "design-patterns",
            "distributed-system",
            "microservices",
            "domain-driven-design",
        )
        or s >= 20
    ):
        return "L4"
    if has(tags, "naming", "coding-style", "naming-standards") and s < 5:
        return "L2"
    return "L3"


def codereview(tags, s, r):
    if has(tags, "beginner"):
        return "L2"
    if has(tags, "performance", "concurrency", "security", "multithreading", "memory-management") or s >= 20:
        return "L4"
    return "L3"


MATH_L1 = ("arithmetic", "fractions", "percentages", "word-problem")
MATH_L2 = ("algebra-precalculus", "trigonometry", "quadratics", "geometry", "exponentiation", "logarithms")
MATH_L3 = (
    "calculus",
    "linear-algebra",
    "probability",
    "real-analysis",
    "statistics",
    "combinatorics",
    "ordinary-differential-equations",
    "integration",
    "sequences-and-series",
    "discrete-mathematics",
)
MATH_L4 = (
    "abstract-algebra",
    "functional-analysis",
    "algebraic-topology",
    "measure-theory",
    "group-theory",
    "complex-analysis",
    "differential-geometry",
    "algebraic-geometry",
    "commutative-algebra",
    "number-theory",
    "galois-theory",
    "category-theory",
    "representation-theory",
)


def mathse(tags, s, r):
    if has(tags, *MATH_L4):
        return "L5" if s >= 50 else "L4"
    if has(tags, *MATH_L3):
        return "L3"
    if has(tags, *MATH_L2):
        return "L2"
    if has(tags, *MATH_L1):
        return "L1"
    return "L3"


def mathoverflow(tags, s, r):
    return "L4" if has(tags, "soft-question", "reference-request") or s <= 0 or r.get("ClosedDate") else "L5"


def stats(tags, s, r):
    if has(tags, "self-study"):
        return "L2"
    return "L4" if has(tags, "mathematical-statistics", "bayesian", "mcmc") or s >= 20 else "L3"


def philosophy(tags, s, r):
    if has(tags, "logic", "metaphysics", "epistemology") or s >= 15:
        return "L4"
    return "L2" if s <= 1 else "L3"


def ux(tags, s, r):
    if has(tags, "research", "accessibility") and s >= 10:
        return "L4"
    return "L2" if s <= 2 else "L3"


def by_score(lo: int, hi: int, base: str = "L3", low: str = "L2", high: str = "L4") -> Level:
    return lambda tags, s, r: high if s >= hi else low if s <= lo else base


def cstheory(tags, s, r):
    return "L5" if s >= 5 else "L4"


def puzzling(tags, s, r):
    if has(tags, "riddle", "wordplay") and s < 10:
        return "L2"
    return "L4" if has(tags, "logical-deduction", "mathematics", "grid-deduction") and s >= 10 else "L3"


def worldbuilding(tags, s, r):
    return "L5" if s >= 40 else "L4" if s >= 10 else "L3"


def interpersonal(tags, s, r):
    return "L1" if s <= 3 else "L2" if s < 20 else "L3"


# ---------------------------------------------------------------- Stack Overflow: tags decide the type

FRONTEND = (
    "html",
    "css",
    "reactjs",
    "vue.js",
    "angular",
    "svelte",
    "next.js",
    "tailwind-css",
    "flexbox",
    "css-grid",
    "jquery",
    "dom",
    "bootstrap",
    "sass",
    "react-hooks",
    "vuejs3",
    "angularjs",
    "typescript",
)
SQL = (
    "sql",
    "mysql",
    "postgresql",
    "sql-server",
    "sqlite",
    "oracle",
    "tsql",
    "plsql",
    "pandas",
    "dataframe",
    "group-by",
    "join",
    "query-optimization",
    "database-design",
)
SHELL = (
    "bash",
    "shell",
    "docker",
    "kubernetes",
    "linux",
    "git",
    "powershell",
    "nginx",
    "dockerfile",
    "docker-compose",
    "github-actions",
    "ansible",
    "terraform",
    "makefile",
    "cron",
)
_ERRORISH = re.compile(
    r"(?i)\b(error|exception|not working|doesn't work|does not work|fails?|failing|crash|"
    r"undefined|null ?pointer|segmentation fault|traceback|unexpected|wrong output|bug)\b"
    r"|\b\w+(Error|Exception)\b"
)


# Tags that decide the type on any site, before the site's own rule (the new v2 types).
TESTING = (
    "unit-testing",
    "testing",
    "pytest",
    "junit",
    "jestjs",
    "mocking",
    "mockito",
    "selenium",
    "cypress",
    "playwright",
    "tdd",
    "integration-testing",
    "test-automation",
    "automated-tests",
    "testng",
    "rspec",
    "phpunit",
    "xunit",
    "nunit",
    "moq",
    "vitest",
    "react-testing-library",
    "python-unittest",
    "code-coverage",
)
SECURITY = (
    "security",
    "authentication",
    "oauth",
    "oauth-2.0",
    "jwt",
    "xss",
    "csrf",
    "sql-injection",
    "encryption",
    "cryptography",
    "ssl",
    "tls",
    "spring-security",
    "penetration-testing",
    "vulnerability",
    "firewall",
    "selinux",
    "malware",
    "hashing",
    "passwords",
    "csp",
    "content-security-policy",
    "openssl",
    "certificates",
    "iptables",
)
ML = (
    "machine-learning",
    "deep-learning",
    "neural-network",
    "neural-networks",
    "tensorflow",
    "keras",
    "pytorch",
    "scikit-learn",
    "nlp",
    "huggingface-transformers",
    "large-language-model",
    "openai-api",
    "langchain",
    "conv-neural-network",
    "computer-vision",
    "classification",
    "xgboost",
    "reinforcement-learning",
    "transformer",
    "lstm",
    "cross-validation",
    "random-forest",
)


def tag_type(tags: set[str]) -> str | None:
    if has(tags, *TESTING):
        return "testing"
    if has(tags, *SECURITY):
        return "security"
    if has(tags, *ML):
        return "ml_data_science"
    return None


def so_typer(tags, title):
    if has(tags, *FRONTEND) and not has(tags, "node.js", "express"):
        return "frontend_ui"
    if has(tags, *SQL):
        return "data_sql"
    if has(tags, *SHELL):
        return "devops_shell"
    if _ERRORISH.search(title):
        return "debugging"
    if has(
        tags,
        "python",
        "java",
        "c#",
        "c++",
        "go",
        "rust",
        "node.js",
        "algorithm",
        "c",
        "kotlin",
        "ruby",
        "php",
        "javascript",
        "data-structures",
        "recursion",
    ):
        return "backend_logic"
    return None


def so_level(tags, s, r):
    if (
        has(
            tags,
            "performance",
            "concurrency",
            "multithreading",
            "memory-leaks",
            "query-optimization",
            "accessibility",
            "compiler-optimization",
            "lock-free",
        )
        and s >= 20
    ):
        return "L4"
    if s >= 100:
        return "L4"
    if has(tags, "html", "css") and not has(tags, "reactjs", "angular", "vue.js") and s <= 2:
        return "L1" if len(r["Title"]) < 50 else "L2"
    if s <= 0:
        return "L2"
    if has(tags, "reactjs", "angular", "vue.js", "join", "group-by", "spring", "django", "asyncio") or s >= 5:
        return "L3"
    return "L2"


SITES = [
    Site("serverfault.com", 3, _const("devops_shell"), serverfault),
    Site("unix.stackexchange.com", 2, _const("devops_shell"), unix),
    Site("devops.stackexchange.com", 1, _const("devops_shell"), devops),
    Site("askubuntu.com", 1, _const("devops_shell"), askubuntu),
    Site("softwareengineering.stackexchange.com", 1, _const("architecture_planning"), softeng),
    Site("codereview.stackexchange.com", 2, _const("code_explain_review"), codereview, tag_override=False),
    Site("math.stackexchange.com", 2, _const("math_quant"), mathse, tag_override=False),
    Site("mathoverflow.net", 1, _const("math_quant"), mathoverflow, tag_override=False),
    Site("stats.stackexchange.com", 1, _const("math_quant"), stats),
    Site("philosophy.stackexchange.com", 1, _const("reasoning"), philosophy, tag_override=False),
    Site("puzzling.stackexchange.com", 1, _const("reasoning"), puzzling, tag_override=False),
    Site("cstheory.stackexchange.com", 1, _const("backend_logic"), cstheory, tag_override=False),
    Site("ux.stackexchange.com", 1, _const("frontend_ui"), ux, tag_override=False),
    Site("dba.stackexchange.com", 1, _const("data_sql"), by_score(0, 15)),
    Site("physics.stackexchange.com", 1, _const("science_engineering"), by_score(1, 25), tag_override=False),
    Site("history.stackexchange.com", 1, _const("general_knowledge"), by_score(2, 30, low="L2")),
    Site("law.stackexchange.com", 1, _const("law_finance"), by_score(1, 20), tag_override=False),
    Site("writers.stackexchange.com", 1, _const("writing_editing"), by_score(1, 15), tag_override=False),
    Site("worldbuilding.stackexchange.com", 1, _const("creative"), worldbuilding, tag_override=False),
    Site("interpersonal.stackexchange.com", 1, _const("conversation"), interpersonal, tag_override=False),
    Site(
        "workplace.stackexchange.com",
        1,
        _const("conversation"),
        by_score(2, 40, base="L2", low="L1", high="L3"),
        tag_override=False,
    ),
    Site("stackoverflow.com", 6, so_typer, so_level),
    # v2 types
    Site("sqa.stackexchange.com", 1, _const("testing"), by_score(1, 15), tag_override=False),
    Site("crypto.stackexchange.com", 1, _const("security"), by_score(2, 25, base="L4", low="L3", high="L5")),
    Site("reverseengineering.stackexchange.com", 1, _const("security"), by_score(1, 15)),
    Site("datascience.stackexchange.com", 1, _const("ml_data_science"), by_score(1, 15)),
    Site("ai.stackexchange.com", 1, _const("ml_data_science"), by_score(1, 15, high="L5")),
    Site(
        "chemistry.stackexchange.com", 1, _const("science_engineering"), by_score(1, 20), tag_override=False
    ),
    Site("biology.stackexchange.com", 1, _const("science_engineering"), by_score(1, 20), tag_override=False),
    Site(
        "engineering.stackexchange.com", 1, _const("science_engineering"), by_score(1, 15), tag_override=False
    ),
    Site(
        "electronics.stackexchange.com", 1, _const("science_engineering"), by_score(1, 20), tag_override=False
    ),
    Site(
        "astronomy.stackexchange.com", 1, _const("science_engineering"), by_score(1, 20), tag_override=False
    ),
    Site(
        "earthscience.stackexchange.com",
        1,
        _const("science_engineering"),
        by_score(1, 15),
        tag_override=False,
    ),
    Site(
        "health.stackexchange.com",
        1,
        _const("medical_health"),
        by_score(1, 15, base="L2", low="L1", high="L3"),
        tag_override=False,
    ),
    Site("bioinformatics.stackexchange.com", 1, _const("science_engineering"), by_score(1, 10, high="L5")),
    Site(
        "money.stackexchange.com",
        1,
        _const("law_finance"),
        by_score(1, 20, base="L2", low="L1", high="L3"),
        tag_override=False,
    ),
    Site("economics.stackexchange.com", 1, _const("law_finance"), by_score(1, 15), tag_override=False),
    Site(
        "quant.stackexchange.com", 1, _const("law_finance"), by_score(1, 15, base="L4", low="L3", high="L5")
    ),
    Site("skeptics.stackexchange.com", 1, _const("general_knowledge"), by_score(5, 50), tag_override=False),
    Site(
        "travel.stackexchange.com",
        1,
        _const("general_knowledge"),
        by_score(1, 20, base="L2", low="L1", high="L3"),
        tag_override=False,
    ),
    Site(
        "cooking.stackexchange.com",
        1,
        _const("general_knowledge"),
        by_score(1, 15, base="L2", low="L1", high="L3"),
        tag_override=False,
    ),
    Site("politics.stackexchange.com", 1, _const("general_knowledge"), by_score(2, 25), tag_override=False),
]


def _pick(rows: list[dict], site: Site, rng: random.Random) -> list[dict]:
    cells: dict[tuple[str, str], list[dict]] = defaultdict(list)
    for r in rows:
        if r.get("PostTypeId") not in (None, 1, "1") or r.get("ClosedDate") or not r.get("Title"):
            continue
        tags = tags_of(r.get("Tags"))
        type_ = (tag_type(tags) if site.tag_override else None) or site.typer(tags, r["Title"])
        if not type_:
            continue
        score = int(r.get("Score") or 0)
        if score < -2:
            continue
        r["_type"], r["_level"], r["_tags"] = type_, site.level(tags, score, r), sorted(tags)
        cells[(type_, r["_level"])].append(r)
    out = []
    for key in sorted(cells):
        items = cells[key]
        out += items if len(items) <= PER_CELL else rng.sample(items, PER_CELL)
    return out


def stack_exchange_site(site: Site, rng: random.Random):
    rows = list(hub.scan(site.paths(), SE_CHEAP))
    chosen = _pick(rows, site, rng)
    hub.read_columns(chosen, ["Body"])
    out = []
    for r in chosen:
        body = html_to_text(r.get("Body") or "")
        if len(body) < 30:
            continue
        qid = r["Id"]
        author = r.get("UserDisplayName") or r.get("OwnerDisplayName") or ""
        user = r.get("OwnerUserId")
        out.append(
            rec(
                f"{r['Title'].strip()}\n\n{body}",
                r["_type"],
                r["_level"],
                f"{site.site}:{qid}",
                f"https://{site.site}/q/{qid}",
                question_id=qid,
                site=site.site,
                author=author or (f"user {user}" if user else "anonymous"),
                author_url=f"https://{site.site}/users/{user}" if user else "",
                content_licence=r.get("ContentLicense"),
                score=r.get("Score"),
                tags=r["_tags"],
            )
        )
    return out


def stack_exchange(rng: random.Random):
    out = []
    for site in SITES:
        out += stack_exchange_site(site, random.Random(f"{rng.random()}:{site.site}"))
    return out


# ---------------------------------------------------------------- WildChat: first user turn, English only

WILDCHAT_REPO = "allenai/WildChat-1M"
WILDCHAT_FILES = 3  # of 14

_LANGS = (
    "english|french|spanish|german|italian|portuguese|dutch|russian|ukrainian|polish|czech|turkish|"
    "arabic|hebrew|persian|farsi|hindi|urdu|bengali|tamil|chinese|mandarin|cantonese|japanese|korean|"
    "vietnamese|thai|indonesian|malay|tagalog|filipino|swahili|greek|swedish|norwegian|danish|finnish|"
    "romanian|hungarian|latin"
)
_WC_TYPES = [
    (
        "translation",
        re.compile(
            rf"(?i)\btranslat(e|ion|ing)\b.{{0,80}}\b(into|to|from|in)\s+({_LANGS})\b"
            rf"|^\s*translate\b|\b(how do (you|i) say|what is) .{{0,60}} in ({_LANGS})\b"
        ),
    ),
    (
        "summarization",
        re.compile(r"(?i)\b(summari[sz]e|summari[sz]ation|summary of|tl;?dr|sum up|condense)\b"),
    ),
    (
        "extraction_classification",
        re.compile(
            r"(?i)\b(extract|classify|classification of|categori[sz]e|sentiment|named entit\w*|"
            r"keywords? from|pull out (the|all)|label (each|the following|these)|tag (each|these))\b"
        ),
    ),
    (
        "creative",
        re.compile(
            r"(?i)\b(write|compose)\b.{0,40}\b(story|poem|song|lyrics|haiku|script|scene|fanfic|"
            r"fiction|chapter|limerick|sonnet)\b|\bstory about\b"
        ),
    ),
    (
        "writing_editing",
        re.compile(
            r"(?i)\b(rewrite|paraphrase|proofread|reword|polish|"
            r"improve (this|the|my)|fix (the )?grammar|make (it|this) (more|sound)|"
            r"cover letter|email to|essay)\b"
        ),
    ),
    (
        "conversation",
        re.compile(
            r"(?i)^(hi|hello|hey|how are you|good (morning|evening)|thanks|thank you|"
            r"i feel|i'm (sad|lonely|bored|stressed|anxious)|can we (talk|chat)|"
            r"what do you think about|do you (like|think|know)|tell me about yourself|"
            r"who are you|are you)\b"
        ),
    ),
    ("general_knowledge", re.compile(r"(?i)^(what|who|when|where|why|how) (is|are|was|were|did|does|do)\b")),
]
ANY_LANGUAGE = {"translation"}  # types whose prompts may carry text in another language


def wildchat_type(text: str) -> str | None:
    if "```" in text or re.search(r"(?m)^\s*(def |class |import |#include|public static)", text):
        return None
    for t, pattern in _WC_TYPES:
        if pattern.search(text[:400]):
            return t
    return None


def wildchat_level(text: str, type_: str) -> str:
    n = len(text)
    if type_ == "conversation":
        return "L1" if n < 120 else "L2" if n < 600 else "L3"
    return "L1" if n < 150 else "L2" if n < 600 else "L3" if n < 2000 else "L4"


def _wildchat_sample(rng: random.Random) -> list[dict]:
    """The same 40,000 English, non-toxic, unredacted conversations for both WildChat sources."""
    paths = [
        hub.remote(WILDCHAT_REPO, f"data/train-{i:05d}-of-00014.parquet", revision="main")
        for i in range(WILDCHAT_FILES)
    ]
    light = [
        r
        for r in hub.scan(paths, ["conversation_hash", "language", "toxic", "redacted", "turn"])
        if r.get("language") == "English" and not r.get("toxic") and not r.get("redacted")
    ]
    sample = rng.sample(light, min(40000, len(light)))
    hub.read_columns(sample, ["conversation"])
    return sample


def _usable(turn: dict | None) -> bool:
    return bool(turn) and turn.get("role") == "user" and not turn.get("toxic") and not turn.get("redacted")


def wildchat(rng: random.Random):
    cells: dict[tuple[str, str], list] = defaultdict(list)
    for r in _wildchat_sample(rng):
        conv = r.get("conversation") or []
        first = conv[0] if conv else None
        if not _usable(first):
            continue
        text = (first.get("content") or "").strip()
        if len(text) < 8:
            continue
        type_ = wildchat_type(text)
        if not type_ or (first.get("language") not in (None, "English") and type_ not in ANY_LANGUAGE):
            continue
        level = wildchat_level(text, type_)
        extra = {"any_language": True} if type_ in ANY_LANGUAGE else {}
        cells[(type_, level)].append(
            rec(
                text,
                type_,
                level,
                f"wildchat1m:{first.get('turn_identifier') or r['conversation_hash']}",
                f"https://huggingface.co/datasets/{WILDCHAT_REPO}",
                conversation_hash=r["conversation_hash"],
                **extra,
            )
        )
    out = []
    for key in sorted(cells):
        items = cells[key]
        out += items if len(items) <= PER_CELL else rng.sample(items, PER_CELL)
    return out


FOLLOWUP_MAX_CHARS = 80


def wildchat_followups(rng: random.Random):
    """Real short follow-up messages: a later user turn under 80 characters, one per conversation."""
    out = []
    for r in _wildchat_sample(rng):
        conv = r.get("conversation") or []
        later = [
            t
            for t in conv[1:]
            if _usable(t)
            and t.get("language") in (None, "English")
            and 2 <= len((t.get("content") or "").strip()) <= FOLLOWUP_MAX_CHARS
        ]
        if not later:
            continue
        t = rng.choice(later)
        out.append(
            rec(
                t["content"].strip(),
                "conversation",
                "L1",
                f"wildchat1m:{t.get('turn_identifier') or r['conversation_hash'] + ':' + str(conv.index(t))}",
                f"https://huggingface.co/datasets/{WILDCHAT_REPO}",
                conversation_hash=r["conversation_hash"],
                followup=True,
            )
        )
    return out
