"""The user docs: generated parts up to date, every link and anchor going somewhere real."""

from __future__ import annotations

import importlib.util
import re
import sys
import tomllib
from pathlib import Path

import pytest
from conftest import IN_REPO, REPO

pytestmark = pytest.mark.skipif(not IN_REPO, reason="the docs are in the repository only")

# What a person reads. The training reports and records link to each other freely and are not checked.
USER_DOCS = [
    "README.md",
    "CONTRIBUTING.md",
    "SECURITY.md",
    "docs/CONFIG.md",
    "docs/CLI.md",
    "docs/CLAUDE-CODE.md",
    "docs/TYPES.md",
    "docs/CODEX-ANTIGRAVITY.md",
    "docs/OTHER-TOOLS.md",
    "docs/GUIDE.md",
    "docs/ROADMAP.md",
    "integrations/claude-code/README.md",
]
GITHUB = "https://github.com/sherwinvishesh/Intelligent-Model-Router"
SITE = "https://sherwinvishesh.github.io/Intelligent-Model-Router"

_FENCE = re.compile(r"^```.*?^```", re.M | re.S)
_LINK = re.compile(r"!?\[[^\]]*\]\(([^)\s]+)\)")
_ATTR = re.compile(r'\b(?:href|src)="([^"\s]+)"')


def _gen_docs():
    spec = importlib.util.spec_from_file_location("gen_docs", REPO / "scripts" / "gen_docs.py")
    assert spec and spec.loader
    module = importlib.util.module_from_spec(spec)
    sys.modules["gen_docs"] = module
    spec.loader.exec_module(module)
    return module


def _prose(path: Path) -> str:
    """The text outside code blocks, where a link is a link."""
    return _FENCE.sub("", path.read_text(encoding="utf-8"))


def _links(path: Path) -> list[str]:
    """Markdown links and images, and the href and src of HTML in the page."""
    prose = _prose(path)
    return _LINK.findall(prose) + _ATTR.findall(prose)


def _slug(heading: str) -> str:
    """GitHub's anchor for a heading."""
    text = heading.strip().lower().replace("`", "")
    text = re.sub(r"[^\w\- ]", "", text)
    return text.replace(" ", "-")


def anchors(path: Path) -> set[str]:
    seen: dict[str, int] = {}
    out = set()
    for line in _prose(path).splitlines():
        m = re.match(r"#{1,6} (.+)", line)
        if not m:
            continue
        slug = _slug(m.group(1))
        n = seen.get(slug, 0)
        seen[slug] = n + 1
        out.add(slug if n == 0 else f"{slug}-{n}")
    return out


def test_generated_parts_are_up_to_date():
    files = _gen_docs().updated(REPO)
    stale = [str(path.relative_to(REPO)) for path, (before, after) in files.items() if before != after]
    assert not stale, f"run .venv/bin/python scripts/gen_docs.py; out of date: {stale}"


def test_the_slug_matches_github():
    assert _slug("`imr config set`") == "imr-config-set"
    assert _slug("3. Type") == "3-type"
    assert _slug("Where settings come from") == "where-settings-come-from"
    assert _slug("`imr uninstall-hooks`") == "imr-uninstall-hooks"


@pytest.mark.parametrize("name", USER_DOCS)
def test_every_link_goes_somewhere(name: str):
    doc = REPO / name
    assert doc.is_file(), f"{name} is missing"
    broken = []
    for target in _links(doc):
        if re.match(r"[a-z]+:", target):  # https:, mailto:
            continue
        file, _, anchor = target.partition("#")
        dest = (doc.parent / file).resolve() if file else doc
        if not dest.exists():
            broken.append(f"{target}: no such file")
        elif anchor and dest.suffix == ".md" and anchor not in anchors(dest):
            broken.append(f"{target}: no heading with that anchor")
    assert not broken, f"{name}: " + "; ".join(broken)


def test_the_pypi_readme_links_only_to_absolute_addresses():
    """PyPI shows python/README.md on its own, where a relative link leads nowhere."""
    readme = REPO / "python" / "README.md"
    relative = [t for t in _links(readme) if not re.match(r"https?:", t)]
    assert not relative, f"python/README.md has relative links: {relative}"
    assert any(t.startswith(GITHUB) for t in _links(readme))


def test_the_pypi_readme_shows_the_banner_and_the_demo():
    """PyPI loads each picture from the file itself; the mermaid diagram, which it cannot draw, is out."""
    raw = "https://raw.githubusercontent.com/sherwinvishesh/Intelligent-Model-Router/main/docs/assets/"
    pypi = (REPO / "python" / "README.md").read_text(encoding="utf-8")
    for name in ("banner.svg", "demo.svg"):
        assert (REPO / "docs" / "assets" / name).exists()
        assert f'src="{raw}{name}"' in pypi, name
    assert "```mermaid" in (REPO / "README.md").read_text(encoding="utf-8")
    assert "```mermaid" not in pypi and "pypi: skip" not in pypi
    assert "install intelligent-model-router" in pypi


def test_the_package_metadata_points_at_the_docs():
    meta = tomllib.loads((REPO / "python" / "pyproject.toml").read_text(encoding="utf-8"))["project"]
    assert meta["readme"] == "README.md"
    assert meta["license"] == "Apache-2.0"
    assert (REPO / "python" / "LICENSE").read_text() == (REPO / "LICENSE").read_text()
    for url in meta["urls"].values():
        assert url.startswith(
            (
                GITHUB,
                SITE,
                "https://huggingface.co/sherwinvishesh/",
                "https://huggingface.co/datasets/sherwinvishesh/",
            )
        ), url
    assert meta["urls"]["Homepage"] == SITE + "/"
    assert meta["urls"]["Documentation"] == SITE + "/docs/"
    assert meta["urls"]["Source"] == GITHUB
    for readme in ("README.md", "python/README.md"):
        assert f"install {meta['name']}" in (REPO / readme).read_text(encoding="utf-8"), readme
