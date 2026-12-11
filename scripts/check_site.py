"""Checks the static website before it is deployed.

    python3 scripts/check_site.py website

Checks every page, the docs under website/docs/ too. Fails when a page names a local file that does not
exist, links to an #anchor that no element has (on itself or on the page it names), or breaks its own
Content-Security-Policy (an inline script, a <style> element or a style="" attribute
would be blocked in the browser). Also checks every url() in the CSS. Standard library only, so the
Pages workflow can run it without installing anything.
"""

from __future__ import annotations

import re
import sys
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import urlsplit

# The address the site is served at: an absolute link to it must still name a file in the site.
SITE = "https://sherwinvishesh.github.io/Intelligent-Model-Router/"


class Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.refs: list[tuple[str, str]] = []  # (tag.attr, value)
        self.ids: set[str] = set()
        self.problems: list[str] = []
        self._in_script = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {k: v or "" for k, v in attrs}
        if "id" in a:
            self.ids.add(a["id"])
        if "style" in a:
            self.problems.append(f"<{tag}> has a style attribute; the CSP blocks it")
        if tag == "style":
            self.problems.append("a <style> element; the CSP blocks it")
        if tag == "script" and "src" not in a:
            self._in_script = True
        for attr in ("href", "src"):
            if attr in a:
                self.refs.append((f"{tag}.{attr}", a[attr]))
        if tag == "meta" and a.get("content", "").startswith(SITE):
            self.refs.append(("meta.content", a["content"]))

    def handle_endtag(self, tag: str) -> None:
        if tag == "script":
            self._in_script = False

    def handle_data(self, data: str) -> None:
        if self._in_script and data.strip():
            self.problems.append("an inline <script>; the CSP blocks it")


def local_target(value: str) -> str | None:
    """The site-relative path a reference names, or None when it points elsewhere."""
    if value.startswith(SITE):
        value = value[len(SITE) :] or "index.html"
    parts = urlsplit(value)
    if parts.scheme or value.startswith(("//", "#", "mailto:")):
        return None
    return parts.path or None


def check(root: Path) -> list[str]:
    problems: list[str] = []
    pages: dict[Path, Page] = {}
    for html in sorted(root.rglob("*.html")):
        page = Page()
        page.feed(html.read_text(encoding="utf-8"))
        pages[html.resolve()] = page
    for html, page in pages.items():
        name = html.relative_to(root.resolve()).as_posix()
        problems += [f"{name}: {p}" for p in page.problems]
        for where, value in page.refs:
            if value.startswith("#") and value != "#" and value[1:] not in page.ids:
                problems.append(f"{name}: {where} links to {value}, which no element has")
            path = local_target(value)
            if not path:
                continue
            target = (html.parent / path).resolve()
            if not target.is_file():
                problems.append(f"{name}: {where} names {value}, which does not exist")
                continue
            anchor = urlsplit(value).fragment
            if anchor and target in pages and anchor not in pages[target].ids:
                problems.append(f"{name}: {where} links to {value}, which has no #{anchor}")
    for css in sorted(root.rglob("*.css")):
        for value in re.findall(r"url\(\s*['\"]?([^'\")]+)", css.read_text(encoding="utf-8")):
            path = local_target(value.strip())
            if path and not value.startswith("data:") and not (css.parent / path).resolve().is_file():
                problems.append(f"{css.relative_to(root)}: url({value}) does not exist")
    return problems


def main(argv: list[str]) -> int:
    root = Path(argv[1] if len(argv) > 1 else "website")
    if not (root / "index.html").is_file():
        print(f"no index.html in {root}")
        return 1
    problems = check(root)
    for p in problems:
        print(p)
    if not problems:
        print(f"{root}: every local reference exists and nothing breaks the CSP")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
