"""Builds the website's docs pages from docs/*.md.

    python scripts/gen_site_docs.py           write website/docs/
    python scripts/gen_site_docs.py --check   change nothing; fail when a page is out of date

Each Markdown file in docs/ becomes website/docs/<NAME>.html: the site's header, a sidebar with every
doc, the doc itself, the previous and next doc, and its sections beside it. website/docs/index.html is
the docs' front page. The pages load nothing but the site's own CSS, fonts and icon, and run no script.

Links between docs become links between pages; a link to anything else in the repository goes to the
file on GitHub. Headings get the anchors GitHub gives them, so a link written for GitHub lands here too.
A Markdown file's raw HTML is shown as text, never as markup.
"""

from __future__ import annotations

import html
import json
import re
import sys
from pathlib import Path
from posixpath import dirname, join, normpath

from markdown_it import MarkdownIt

ROOT = Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
OUT = ROOT / "website" / "docs"
GITHUB = json.loads((ROOT / "project.json").read_text())["github_remote"]
BLOB = f"{GITHUB}/blob/main/"

POLICY = (
    "default-src 'none'; style-src 'self'; img-src 'self'; font-src 'self'; "
    "base-uri 'none'; form-action 'none'"
)
MODEL = "https://huggingface.co/sherwinvishesh/intelligent-model-router-engine"
DATASET = "https://huggingface.co/datasets/sherwinvishesh/intelligent-model-router-dataset"
LINKS = [
    ("GitHub", GITHUB),
    ("PyPI", "https://pypi.org/project/intelligent-model-router/"),
    ("The model on Hugging Face", MODEL),
    ("The dataset", DATASET),
    ("Changelog", f"{BLOB}CHANGELOG.md"),
]

# The sidebar, in reading order. A doc not named here goes under "The project", so every doc has a place.
SECTIONS: list[tuple[str, list[tuple[str, str]]]] = [
    (
        "Get started",
        [
            ("index", "Overview"),
            ("CLAUDE-CODE", "Claude Code"),
            ("CODEX-ANTIGRAVITY", "Codex and Antigravity"),
            ("OTHER-TOOLS", "Other tools"),
            ("GUIDE", "The full guide"),
        ],
    ),
    (
        "Reference",
        [
            ("CLI", "The imr command"),
            ("CONFIG", "Settings"),
            ("TYPES", "Prompt types"),
        ],
    ),
    (
        "The model",
        [
            ("MODEL-REPORT", "Model report"),
            ("LABEL-REPORT", "Label report"),
            ("BAKEOFF-REPORT", "Bake-off report"),
            ("DATASET-REPORT", "Dataset report"),
            ("LABELLING", "How it was labelled"),
            ("RUNBOOK", "Train it yourself"),
        ],
    ),
    (
        "The project",
        [
            ("ROADMAP", "Roadmap"),
            ("DECISIONS", "Decisions"),
            ("VERIFIED", "Verified facts"),
            ("EXPERIMENT-LOG", "Experiment log"),
            ("LIBRARY-IDEA", "The library idea"),
        ],
    ),
]

# Working files for whoever builds imr: kept on GitHub, not published as pages. A link to one goes there.
SKIP = {"SPEC", "PROGRESS", "LIBRARY-PLAN", "IDEA"}

# One line per doc for the front page's catalog and the page's description.
ABOUT = {
    "CLAUDE-CODE": "Start Claude Code with every prompt routed, read the status line, and undo it all.",
    "CODEX-ANTIGRAVITY": "OpenAI Codex across the GPT models, Google Antigravity across the Gemini models.",
    "OTHER-TOOLS": "aider, OpenCode and anything that speaks the OpenAI API, through the local proxy.",
    "GUIDE": "Everything in one place: every agent, local models, the Python library, the model on its own.",
    "CLI": "Every imr command and option, with its exit codes.",
    "CONFIG": "Profiles, tiers, types, rules, fallbacks and every setting, and where each one is read from.",
    "TYPES": "The 24 kinds of prompt the model tells apart, and how to send one kind to one model.",
    "MODEL-REPORT": "How the model scores on 1,647 prompts it never saw, the misses included.",
    "LABEL-REPORT": "How two judges labelled 33,414 prompts, and how far they agree.",
    "BAKEOFF-REPORT": "Three judge prompts tried on 600 prompts with known difficulty, and the one chosen.",
    "DATASET-REPORT": "Where the 33,000 prompts come from, their licences, and how they were split.",
    "LABELLING": "How the labels were made: the two judges, the prompt they were given, and how to run it.",
    "RUNBOOK": "Label, train and publish the model yourself, step by step.",
    "ROADMAP": "What version 0.1 does, what it does not, and what may come next.",
    "DECISIONS": "Every design decision, dated, with the reason behind it.",
    "VERIFIED": "Each outside fact imr relies on, checked against its source, with the date.",
    "EXPERIMENT-LOG": "Every data, labelling and training run: command, seed, cost and result.",
    "LIBRARY-IDEA": "The idea behind the library, written before it was built, and how it compares.",
}

# The front page: the way in, in order, each to the doc that has it.
START = [
    ("Install it", "pip install intelligent-model-router, then imr setup.", "CLAUDE-CODE.html#start"),
    (
        "Route Claude Code",
        "imr claude starts Claude Code with every prompt routed.",
        "CLAUDE-CODE.html#what-you-see",
    ),
    (
        "Pick your profile",
        "Four built in, from best quality to max savings, or your own.",
        "CONFIG.html#profiles",
    ),
    ("See why", "imr why shows where the last prompt went, and the reason.", "CLI.html#imr-why"),
]

FEATURES = [
    (
        "Scored on your machine",
        "A small model reads each prompt and gives its type (24 of them) and how hard it is, from 0 to 1."
        " Prompts are never sent anywhere to be scored.",
        "MODEL-REPORT.html",
    ),
    (
        "Four Claude models, one ladder",
        "Easy prompts go to Haiku, everyday work to Sonnet, hard work to Opus and the hardest to Fable."
        " You choose where the lines go.",
        "CONFIG.html#tiers",
    ),
    (
        "Made for long sessions",
        "A follow-up keeps its task's model, and stepping down waits until it pays, so the prompt cache is"
        " not thrown away.",
        "CLAUDE-CODE.html#while-you-work",
    ),
    (
        "Your rules win",
        "Pin a model, add a rule for a type or a word, set fallbacks, or share a profile with your team.",
        "CONFIG.html#rules",
    ),
    (
        "More than Claude Code",
        "Codex, aider, OpenCode and anything that speaks the OpenAI API, local models, a Python library"
        " and a local HTTP server.",
        "GUIDE.html",
    ),
    (
        "Open about how it was made",
        "33,000 prompts, two judges, a bake-off and every result, published with the code.",
        "LABEL-REPORT.html",
    ),
]

TASKS = [
    ("Set up once", "imr setup", "CLI.html#imr-setup"),
    ("Start Claude Code, routed", "imr claude", "CLI.html#imr-claude"),
    ("Check that everything works", "imr doctor", "CLI.html#imr-doctor"),
    ("See where the last prompt went", "imr why", "CLI.html#imr-why"),
    ("Try a prompt without sending it", 'imr route "add a retry to the uploader"', "CLI.html#imr-route"),
    ("Spend less", "imr profile use save-money", "CLI.html#imr-profile-use"),
    ("Send everything to one model", "imr pin opus", "CLI.html#imr-pin"),
    ("Stop routing for a while", "imr off", "CLI.html#imr-off"),
    ("See what you saved", "imr report", "CLI.html#imr-report"),
]


def esc(text: str) -> str:
    return html.escape(text, quote=True)


def slug(text: str) -> str:
    """A heading's anchor, made as GitHub makes it."""
    text = re.sub(r"[^\w\- ]", "", text.strip().lower())
    return text.replace(" ", "-")


def href_for(href: str, page: str) -> str:
    """Where a link in docs/<page>.md goes on the site."""
    if re.match(r"^[a-z][a-z0-9+.-]*:", href, re.I) or href.startswith(("#", "//")):
        return href
    path, _, anchor = href.partition("#")
    hash_ = f"#{anchor}" if anchor else ""
    target = normpath(join(dirname(f"docs/{page}.md"), path)) if path else f"docs/{page}.md"
    if (
        target.startswith("docs/")
        and target.endswith(".md")
        and "/" not in target[5:]
        and target[5:-3] not in SKIP
    ):
        return f"{target[5:-3]}.html{hash_}"
    return f"{BLOB}{target}{hash_}"


def plain(inline) -> str:
    """The text of an inline token: words and code, without the Markdown."""
    return "".join(c.content for c in inline.children or [] if c.type in ("text", "code_inline"))


def render(text: str, page: str) -> tuple[str, list[tuple[int, str, str]]]:
    """The doc as HTML, and its headings as (depth, id, inner HTML)."""
    md = MarkdownIt("commonmark", {"html": False}).enable(["table", "strikethrough"])
    # Whole-line comments are notes for whoever edits the file (the generated-section markers).
    text = "\n".join(line for line in text.splitlines() if not re.fullmatch(r"\s*<!--.*-->\s*", line))
    tokens = md.parse(text)
    headings: list[tuple[int, str, str]] = []
    used: dict[str, int] = {}
    for i, tok in enumerate(tokens):
        if tok.type == "heading_open":
            inline = tokens[i + 1]
            base = slug(plain(inline))
            n = used.get(base, 0)
            used[base] = n + 1
            ident = base if n == 0 else f"{base}-{n}"
            tok.attrSet("id", ident)
            inner = md.renderer.render(inline.children or [], md.options, {})
            headings.append((int(tok.tag[1]), ident, re.sub(r"</?a\b[^>]*>", "", inner)))
        elif tok.type == "inline":
            for child in tok.children or []:
                if child.type == "link_open":
                    child.attrSet("href", href_for(str(child.attrGet("href") or ""), page))

    def fence(_renderer, tokens, idx, _options, _env):
        tok = tokens[idx]
        lang = tok.info.strip().split(" ")[0].lower()
        label = {"sh": "Shell", "bash": "Shell", "console": "Shell", "json": "JSON", "jsonc": "JSON",
                 "python": "Python", "py": "Python", "toml": "TOML", "yaml": "YAML", "js": "JavaScript",
                 "ts": "TypeScript", "text": "", "": ""}.get(lang, lang.capitalize())  # fmt: skip
        code = esc(tok.content)
        if label == "Shell":
            code = re.sub(r"(^|[ \t])(#[^\n]*)", r'\1<span class="cm">\2</span>', code, flags=re.M)
        head = f'<div class="code-head">{esc(label)}</div>' if label else ""
        return f'<div class="code">{head}<pre><code>{code}</code></pre></div>\n'

    md.add_render_rule("fence", fence)
    md.add_render_rule("code_block", fence)
    body = md.renderer.render(tokens, md.options, {})
    body = body.replace("<table>", '<div class="table"><table>').replace("</table>", "</table></div>")
    # Column alignment comes out as style="", which the CSP blocks; a class does the same.
    body = re.sub(r' style="text-align:(left|right|center)"', r' class="al-\1"', body)
    return body, headings


def summary(text: str) -> tuple[str, str]:
    """A doc's title, and the first sentence of its first paragraph."""
    title = re.search(r"^#\s+(.+)$", text, re.M)
    name = (title.group(1) if title else "Untitled").replace("`", "").strip()
    after = text[title.end() :] if title else text
    para = next(
        (
            b.strip()
            for b in re.split(r"\n\s*\n", after)
            if b.strip() and not re.match(r"[#|>`\-*<0-9]", b.strip())
        ),
        "",
    )
    para = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", re.sub(r"\s+", " ", para)).replace("`", "")
    para = re.sub(r"\*\*?([^*]+)\*\*?", r"\1", para)
    first = re.match(r"(.+?[.:])(\s|$)", para)
    return name, (first.group(1) if first else para)


def groups(found: dict[str, str]) -> list[tuple[str, list[tuple[str, str]]]]:
    placed: set[str] = set()
    out: list[tuple[str, list[tuple[str, str]]]] = []
    for group, docs in SECTIONS:
        pages = [(k, label) for k, label in docs if k == "index" or k in found]
        placed.update(k for k, _ in pages)
        out.append((group, pages))
    rest = sorted(k for k in found if k not in placed)
    out[-1][1].extend((k, found[k]) for k in rest)
    return [(g, p) for g, p in out if p]


def side_nav(gs, key: str, label: str) -> str:
    blocks = []
    for group, pages in gs:
        items = "".join(
            f'<li><a href="{esc(k)}.html"{" aria-current=" + chr(34) + "page" + chr(34) if k == key else ""}>'
            f"{esc(name)}</a></li>"
            for k, name in pages
        )
        blocks.append(f'<p class="side-title">{esc(group)}</p><ul>{items}</ul>')
    return f'<nav class="side-nav" aria-label="{esc(label)}">{"".join(blocks)}</nav>'


def toc(headings) -> str:
    h2 = [h for h in headings if h[0] == 2]
    h3 = [h for h in headings if h[0] == 3]
    deep = 0 < len(h3) <= 24
    shown = [h for h in headings if h[0] == 2 or (deep and h[0] == 3)]
    if len(h2) + (len(h3) if deep else 0) < 2:
        return ""
    items = "".join(f'<li class="t{d}"><a href="#{esc(i)}">{inner}</a></li>' for d, i, inner in shown)
    return f'<ul class="toc-list">{items}</ul>'


def minutes(text: str) -> int:
    return max(1, round(len(text.split()) / 230))


def page(key: str, title: str, about: str, body: str, headings, gs, read: int | None = None) -> str:
    flat = [(k, name, g) for g, pages in gs for k, name in pages]
    at = next(i for i, (k, _, _) in enumerate(flat) if k == key)
    _, label, group = flat[at]
    prev = flat[at - 1] if at > 0 else None
    nxt = flat[at + 1] if at + 1 < len(flat) else None
    pager = ""
    for item, cls, word in ((prev, "prev", "Previous"), (nxt, "next", "Next")):
        pager += (
            f'<a class="{cls}" href="{item[0]}.html" rel="{cls}"><span>{word}</span>{esc(item[1])}</a>'
            if item
            else "<span></span>"
        )
    contents = toc(headings)
    meta = f"<span>{esc(group)}</span>"
    if read is not None:
        meta += f"<span>{read} min read</span>"
        meta += f'<a href="{BLOB}docs/{key}.md">Edit on GitHub</a>'
    lead = f'<p class="doc-meta">{meta}</p>'
    if contents:
        lead += f'<details class="toc-inline"><summary>On this page</summary>{contents}</details>'
    article = re.sub(r"</h1>\n", f"</h1>\n{lead}\n", body, count=1) if "</h1>" in body else lead + body
    crumbs = (
        f'<li><a href="index.html">Docs</a></li><li>{esc(group)}</li>'
        f'<li aria-current="page">{esc(label)}</li>'
        if key != "index"
        else '<li aria-current="page">Docs</li>'
    )
    aside = (
        '<aside class="toc"><nav aria-label="On this page">'
        f'<p class="side-title">On this page</p>{contents}</nav></aside>'
        if contents
        else ""
    )
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="{POLICY}">
<title>{esc(title)}: imr docs</title>
<meta name="description" content="{esc(about)}">
<meta name="theme-color" content="#000000">
<link rel="icon" href="../assets/icon.svg" type="image/svg+xml">
<link rel="preload" href="../assets/fonts/work-sans.woff2" as="font" type="font/woff2" crossorigin>
<link rel="stylesheet" href="../assets/site.css">
<link rel="stylesheet" href="../assets/docs.css">
</head>
<body class="docs">
<a class="skip" href="#doc">Skip to the doc</a>
<header class="top">
  <a class="mark" href="../index.html">imr</a>
  <span class="docs-tag">Docs</span>
  <nav aria-label="Site">
    <a href="index.html"{' aria-current="page"' if key == "index" else ""}>Docs</a>
    <a class="opt" href="../index.html#demo">Demo</a>
    <a class="opt" href="../index.html#install">Install</a>
    <a href="{GITHUB}">GitHub</a>
  </nav>
</header>
<div class="shell">
<aside class="side">
{side_nav(gs, key, "All docs")}
</aside>
<main class="main" id="doc">
<details class="menu"><summary>All docs</summary>{side_nav(gs, key, "All docs, folded")}</details>
<nav class="crumbs" aria-label="Breadcrumb"><ol>{crumbs}</ol></nav>
<article class="doc{" home" if key == "index" else ""}">
{article}</article>
<nav class="pager" aria-label="Previous and next">{pager}</nav>
{FOOTER}
</main>
{aside}
</div>
</body>
</html>
"""


FOOTER = f"""<footer class="dfoot">
  <p><a href="../index.html">Intelligent Model Router (imr)</a>: the right Claude for every prompt.
  Free and open source under Apache-2.0.</p>
  <p>Made with ❤️ by <a href="https://github.com/sherwinvishesh">Sherwin Vishesh Jathanna</a>.
  Copyright © 2026.</p>
  <p class="links">{"".join(f'<a href="{u}">{n}</a>' for n, u in LINKS)}</p>
</footer>"""


def home(about: dict[str, str], gs) -> tuple[str, list[tuple[int, str, str]]]:
    headings: list[tuple[int, str, str]] = []

    def h2(ident: str, text: str) -> str:
        headings.append((2, ident, esc(text)))
        return f'<h2 id="{ident}">{esc(text)}</h2>'

    steps = "".join(f'<li><a href="{h}"><b>{esc(n)}</b><span>{esc(t)}</span></a></li>' for n, t, h in START)
    features = "".join(f'<li><h3><a href="{h}">{esc(n)}</a></h3><p>{esc(t)}</p></li>' for n, t, h in FEATURES)
    tasks = "".join(
        f'<tr><td>{esc(t)}</td><td><code>{esc(c)}</code></td><td><a href="{h}">Read more</a></td></tr>'
        for t, c, h in TASKS
    )
    catalog = []
    for group, pages in gs:
        items = "".join(
            f'<li><a href="{k}.html">{esc(name)}</a><p>{esc(about.get(k, ""))}</p></li>'
            for k, name in pages
            if k != "index"
        )
        if items:
            catalog.append(f'<h3 id="{slug(group)}">{esc(group)}</h3><ul class="catalog">{items}</ul>')
    body = "\n".join(
        [
            "<h1>imr docs</h1>",
            '<p class="lead">Intelligent Model Router (imr) sends each prompt to the Claude model it'
            " needs: Haiku for the easy ones, Sonnet for everyday work, Opus for hard work and Fable for"
            " the hardest. A small model scores every prompt on your machine, in under a tenth of a"
            " second. These pages show how to set it up, how to tune it, and how the model was made.</p>",
            '<div class="code"><div class="code-head">Shell</div><pre><code>'
            "pip install intelligent-model-router\nimr setup\nimr claude</code></pre></div>",
            h2("start-here", "Start here"),
            f'<ol class="start">{steps}</ol>',
            h2("what-imr-does", "What imr does"),
            f'<ul class="features">{features}</ul>',
            h2("common-tasks", "Common tasks"),
            '<div class="table"><table><thead><tr><th>To do this</th><th>Run</th><th>Guide</th></tr></thead>'
            f"<tbody>{tasks}</tbody></table></div>",
            '<p>Every command and option is in <a href="CLI.html">the imr command</a> reference.</p>',
            h2("all-docs", "All docs"),
            *catalog,
            "",
        ]
    )
    return body, headings


def build() -> dict[str, str]:
    """Every page, by its file name under website/docs/."""
    texts = {p.stem: p.read_text(encoding="utf-8") for p in sorted(DOCS.glob("*.md")) if p.stem not in SKIP}
    found = {k: summary(t)[0] for k, t in texts.items()}
    gs = groups(found)
    labels = {k: name for _, pages in gs for k, name in pages}
    about: dict[str, str] = {}
    pages: dict[str, str] = {}
    for key, text in texts.items():
        title, first = summary(text)
        line = ABOUT.get(key, first)
        about[key] = line
        body, heads = render(text, key)
        heads = [h for h in heads if h[0] > 1]
        pages[f"{key}.html"] = page(key, labels.get(key, title), line, body, heads, gs, minutes(text))
    body, heads = home(about, gs)
    pages["index.html"] = page(
        "index", "Overview", "How to set up imr, tune it, and how its model was made.", body, heads, gs
    )
    return pages


def main(argv: list[str]) -> int:
    pages = build()
    if "--check" in argv:
        stale = [n for n, t in pages.items() if not (OUT / n).is_file() or (OUT / n).read_text() != t]
        extra = [p.name for p in OUT.glob("*.html") if p.name not in pages] if OUT.is_dir() else []
        for n in stale:
            print(f"website/docs/{n} is out of date")
        for n in extra:
            print(f"website/docs/{n} has no doc behind it")
        if stale or extra:
            print("run: python scripts/gen_site_docs.py")
            return 1
        print(f"website/docs: {len(pages)} pages up to date")
        return 0
    OUT.mkdir(parents=True, exist_ok=True)
    for p in OUT.glob("*.html"):
        if p.name not in pages:
            p.unlink()
    for name, text in pages.items():
        (OUT / name).write_text(text, encoding="utf-8")
    print(f"wrote {len(pages)} pages to website/docs/")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
