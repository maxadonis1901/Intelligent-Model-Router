"""Writes the reference parts of the docs from the code, so they cannot drift from it.

    .venv/bin/python scripts/gen_docs.py           # rewrite the generated parts
    .venv/bin/python scripts/gen_docs.py --check   # exit 1 if any is out of date (the tests run this)

Each generated part sits between two markers in a Markdown file:

    <!-- generated: cli -->
    ...
    <!-- end generated: cli -->

Only the text between them is replaced. The rest of each file is written by hand.

python/README.md, the page PyPI shows, is written whole from README.md with its links made absolute.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from collections.abc import Callable, Iterator
from importlib import resources
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]


def _data(name: str):
    return json.loads(resources.files("intelligent_model_router").joinpath("data", name).read_text("utf-8"))


def _cell(text: str) -> str:
    """Text that is safe inside a Markdown table cell."""
    return " ".join(str(text).split()).replace("|", "\\|")


def _code(text: str) -> str:
    text = str(text)
    if "`" in text:
        return f"`` {text} ``"
    return f"`{text}`"


# ---------------------------------------------------------------------------------- the command line


def _help(action: argparse.Action) -> str:
    """An argument's help, with argparse's %(default)s and %% expanded as --help shows them."""
    if not action.help or action.help == argparse.SUPPRESS:
        return ""
    params = {k: v for k, v in vars(action).items() if v is not argparse.SUPPRESS}
    if params.get("choices") is not None:
        params["choices"] = ", ".join(map(str, params["choices"]))
    return action.help % params


def _metavar(action: argparse.Action) -> str:
    if action.metavar is not None:
        return action.metavar if isinstance(action.metavar, str) else " ".join(action.metavar)
    if action.choices is not None and not isinstance(action, argparse._SubParsersAction):
        return "{" + ",".join(map(str, action.choices)) + "}"
    return action.dest.upper() if action.option_strings else action.dest


def _takes_value(action: argparse.Action) -> bool:
    return action.nargs != 0


def _arguments(p: argparse.ArgumentParser) -> list[argparse.Action]:
    return [
        a
        for a in p._actions
        if not isinstance(a, argparse._HelpAction | argparse._SubParsersAction)
        and a.help != argparse.SUPPRESS
    ]


def _usage(path: str, p: argparse.ArgumentParser) -> str:
    """One line, written here rather than taken from argparse: its layout changes between Python versions."""
    parts = [path]
    sub = _subparsers(p)
    for a in _arguments(p):
        if isinstance(a, argparse.BooleanOptionalAction):
            parts.append("[" + " | ".join(o for o in a.option_strings if o.startswith("--")) + "]")
        elif a.option_strings:
            flag = next((o for o in a.option_strings if o.startswith("--")), a.option_strings[0])
            text = f"{flag} {_metavar(a)}" if _takes_value(a) else flag
            parts.append(text if a.required else f"[{text}]")
        else:
            name = _metavar(a)
            if a.nargs in ("*", argparse.REMAINDER):
                parts.append(f"[{name}]" if name.endswith("...") else f"[{name} ...]")
            elif a.nargs == "+":
                parts.append(f"{name} [{name} ...]")
            elif a.nargs == "?":
                parts.append(f"[{name}]")
            else:
                parts.append(name)
    if sub is not None:
        word = sub.metavar or "COMMAND"
        parts.append(word if sub.required else f"[{word}]")
    return " ".join(parts)


def _subparsers(p: argparse.ArgumentParser) -> argparse._SubParsersAction | None:
    return next((a for a in p._actions if isinstance(a, argparse._SubParsersAction)), None)


def _commands(
    sub: argparse._SubParsersAction,
) -> Iterator[tuple[str, str, argparse.ArgumentParser, list[str]]]:
    """(name, help, parser, aliases) for each command, in the order they were added; aliases folded in."""
    helps = {c.dest: (c.help or "") for c in sub._choices_actions}
    for name, p in sub.choices.items():
        if name not in helps:
            continue  # an alias: listed with its command
        aliases = [other for other, q in sub.choices.items() if q is p and other != name]
        yield name, helps[name].replace("%%", "%"), p, aliases


def _sentence(text: str) -> str:
    text = text[0].upper() + text[1:]
    return text if text.endswith((".", "?")) else text + "."


def _split_examples(summary: str) -> tuple[str, list[str]]:
    """A command's help, split into its words and the example commands in it ("set it: imr x  |  imr y")."""
    at = summary.find("imr ")
    if at < 0 or (at > 0 and not summary[:at].rstrip().endswith(":")):
        return summary, []
    examples = [e.strip() for e in summary[at:].split("  |  ")]
    return summary[:at].rstrip().rstrip(":"), examples


def _command_section(
    path: str, summary: str, p: argparse.ArgumentParser, aliases: list[str], level: int
) -> list[str]:
    out = [f"{'#' * level} `{path}`", ""]
    text, examples = _split_examples(summary)
    if text:
        out += [_sentence(text), ""]
    if aliases:
        also = ", ".join(_code(path.rsplit(" ", 1)[0] + " " + a) for a in aliases)
        out += [f"Also: {also}.", ""]
    out += ["```", _usage(path, p), "```", ""]
    if examples:
        out += ["For example:", "", "```sh", *examples, "```", ""]
    rows = []
    for a in _arguments(p):
        if a.option_strings:
            flags = ", ".join(a.option_strings)
            name = f"{flags} {_metavar(a)}" if _takes_value(a) else flags
        else:
            name = _metavar(a)
        rows.append(f"| {_code(name)} | {_cell(_help(a))} |")
    if rows:
        out += ["| Argument | What it does |", "|---|---|", *rows, ""]
    sub = _subparsers(p)
    if sub is not None:
        for name, help_, q, more in _commands(sub):
            out += _command_section(f"{path} {name}", help_, q, more, level + 1)
    return out


def cli_reference() -> str:
    from intelligent_model_router.cli import GROUPS, parser
    from intelligent_model_router.cli.base import EXIT_CODES

    top = parser()
    sub = _subparsers(top)
    assert sub is not None
    commands = {name: (help_, p, aliases) for name, help_, p, aliases in _commands(sub)}
    grouped = [name for _, names in GROUPS for name in names]
    missing = sorted(set(commands) - set(grouped))
    if missing:
        raise SystemExit(f"commands in no help group (cli/__init__.py GROUPS): {', '.join(missing)}")

    out = ["| Group | Commands |", "|---|---|"]
    for title, names in GROUPS:
        links = ", ".join(f"[`{n}`](#imr-{n})" for n in names)
        out.append(f"| {title} | {links} |")
    out += ["", "Exit codes:", "", "| Code | Meaning |", "|---|---|"]
    out += [f"| {code} | {_cell(text)} |" for code, text in EXIT_CODES.items()]
    out.append("")
    for title, names in GROUPS:
        out += [f"## {title}", ""]
        for name in names:
            help_, p, aliases = commands[name]
            out += _command_section(f"imr {name}", help_, p, aliases, 3)
    return "\n".join(out).rstrip() + "\n"


# ---------------------------------------------------------------------------------- the settings


def _resolve(schema: dict, node: dict) -> dict:
    """`node` with a local $ref followed; its own description wins over the target's."""
    if "$ref" not in node:
        return node
    name = node["$ref"].rsplit("/", 1)[-1]
    merged = dict(schema["$defs"][name])
    merged.update({k: v for k, v in node.items() if k != "$ref"})
    return merged


def _kind(schema: dict, node: dict) -> str:
    node = _resolve(schema, node)
    if "const" in node:
        return _code(json.dumps(node["const"]))
    if "enum" in node:
        return ", ".join(_code(v) for v in node["enum"])
    if "anyOf" in node:
        kinds = [_kind(schema, n) for n in node["anyOf"]]
        return " or ".join(k for k in kinds if k != "null") + (" or null" if "null" in kinds else "")
    kind = node.get("type")
    if isinstance(kind, list):
        return " or ".join(kind)
    if kind == "array":
        return "list"
    if kind == "object":
        return "object"
    if kind == "number" and "minimum" in node and "maximum" in node:
        return f"number, {node['minimum']} to {node['maximum']}"
    return kind or "any"


def _default(defaults: dict, path: tuple[str, ...]) -> str:
    node = defaults
    for key in path:
        if not isinstance(node, dict) or key not in node:
            return "from the profile" if path[0] in ("tiers", "default_model") else ""
        node = node[key]
    if node in ({}, []):
        return "none"
    if isinstance(node, dict | list):
        return _code(json.dumps(node, separators=(", ", ": ")))
    return _code(json.dumps(node))


def _settings_rows(schema: dict, defaults: dict, env: dict, props: dict, prefix: tuple[str, ...]):
    for key, raw in props.items():
        if key == "$schema":
            continue
        node = _resolve(schema, raw)
        path = (*prefix, key)
        nested = node.get("type") == "object" and "properties" in node
        default = "" if nested else _default(defaults, path)  # each field has its own row below
        yield path, node, _kind(schema, raw), default, env.get(path, "")
        if nested:
            yield from _settings_rows(schema, defaults, env, node["properties"], path)


def config_reference() -> str:
    from intelligent_model_router.config import ENV_SETTINGS, USER_ONLY_KEYS

    schema = _data("config.schema.json")
    defaults = _data("defaults.json")
    env = {path: name for name, (path, _) in ENV_SETTINGS.items()}
    env[("tiers",)] = "IMR_TIERS"
    out = [
        "Every setting, as `imr config set` and the settings files name it. *Yours only* marks the ones a",
        "project's file may not set. Defaults marked *from the profile* depend on the profile in use",
        "(see [Profiles](#profiles)).",
        "",
        "| Setting | Values | Default | Environment | What it does |",
        "|---|---|---|---|---|",
    ]
    for path, node, kind, default, var in _settings_rows(schema, defaults, env, schema["properties"], ()):
        name = _code(".".join(path)) + (" *yours only*" if path[0] in USER_ONLY_KEYS else "")
        out.append(
            f"| {name} | {_cell(kind)} | {_cell(default)} | {_code(var) if var else ''} "
            f"| {_cell(node.get('description', ''))} |"
        )
    return "\n".join(out) + "\n"


def environment_reference() -> str:
    from intelligent_model_router.config import ENV_SETTINGS

    reads = {
        "text": "as given",
        "number": "a number",
        "whole": "a whole number",
        "flag": "1/0, true/false, yes/no, on/off",
    }
    out = ["| Variable | Sets | Read as |", "|---|---|---|"]
    for name, (path, kind) in ENV_SETTINGS.items():
        out.append(f"| `{name}` | `{'.'.join(path)}` | {reads[kind]} |")
    out.append(
        "| `IMR_TIERS` | `tiers` | as `imr tiers set` takes it, e.g. `haiku 30%, sonnet 50%, opus 20%` |"
    )
    return "\n".join(out) + "\n"


def profiles_reference() -> str:
    profiles = {k: v for k, v in _data("profiles.json").items() if not k.startswith("$")}
    default = _data("defaults.json")["profile"]
    out = [
        "| Profile | Tiers, easiest prompts first | What it means |",
        "|---|---|---|",
    ]
    for name, p in profiles.items():
        tiers = ", ".join(f"{t['model']} {round(t['share'] * 100)}%" for t in p["config"]["tiers"])
        mark = " (default)" if name == default else ""
        out.append(f"| `{name}`{mark} | {tiers} | {_cell(p['summary'])} |")
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------------------------- the types


def types_reference() -> str:
    types = _data("types.json")["types"]
    out = ["| # | Type | What it covers |", "|---|---|---|"]
    out += [f"| {i} | `{t['name']}` | {_cell(t['description'])} |" for i, t in enumerate(types, 1)]
    return "\n".join(out) + "\n"


def models_reference() -> str:
    shipped = _data("models.json")
    models = shipped["models"]
    out = [
        "| Name | Model id | Input | Output | Context |",
        "|---|---|---|---|---|",
    ]
    for name, m in sorted(models.items(), key=lambda kv: kv[1]["rank"]):
        price = m.get("price", {})
        out.append(
            f"| `{name}` | `{m['id']}` | ${price.get('input', 0):g} | ${price.get('output', 0):g} "
            f"| {m['context']:,} |"
        )
    out += [
        "",
        (
            f"Prices are US dollars per million tokens, as shipped on {shipped['updated']}; "
            "`imr models update` fetches newer ones."
        ),
    ]
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------------------------- the files

SECTIONS: dict[str, tuple[str, Callable[[], str]]] = {
    "cli": ("docs/CLI.md", cli_reference),
    "settings": ("docs/CONFIG.md", config_reference),
    "environment": ("docs/CONFIG.md", environment_reference),
    "profiles": ("docs/CONFIG.md", profiles_reference),
    "models": ("docs/CONFIG.md", models_reference),
    "types": ("docs/TYPES.md", types_reference),
}


def _pattern(name: str) -> re.Pattern[str]:
    return re.compile(
        rf"(<!-- generated: {re.escape(name)} -->\n)(.*?)(<!-- end generated: {re.escape(name)} -->)",
        re.DOTALL,
    )


def render(text: str, name: str, body: str) -> str:
    pattern = _pattern(name)
    if len(pattern.findall(text)) != 1:
        raise SystemExit(
            f"expected one '<!-- generated: {name} -->' ... '<!-- end generated: {name} -->' pair"
        )
    return pattern.sub(lambda m: m.group(1) + "\n" + body + "\n" + m.group(3), text)


GITHUB = "https://github.com/sherwinvishesh/Intelligent-Model-Router"
# The files themselves, served as images (an SVG comes back as image/svg+xml, so it animates on PyPI).
RAW = "https://raw.githubusercontent.com/sherwinvishesh/Intelligent-Model-Router/main"
_RELATIVE_LINK = re.compile(r"(\]\()(?![a-z]+:)([^)\s]+)(\))")
_RELATIVE_ATTR = re.compile(r'(\b(href|src)=")(?![a-z]+:)([^"\s]+)(")')
_PYPI_SKIP = re.compile(r"<!-- pypi: skip -->\n.*?<!-- pypi: end skip -->\n*", re.DOTALL)


def _absolute(target: str) -> str:
    """Where a link in the README leads when the page is read away from the repository."""
    return f"{GITHUB}{target}" if target.startswith("#") else f"{GITHUB}/blob/main/{target}"


def pypi_readme(repo: Path = REPO) -> str:
    """The README for PyPI: the repository's, with each relative link made absolute.

    PyPI shows the page on its own, where `docs/CONFIG.md` would lead nowhere; a link to a heading
    (`#faq`) goes to that heading of the README on GitHub. HTML links are made absolute too, and an
    image (`src=`) points at the file itself, so the banner and the demo animate there as on GitHub.
    A part between `<!-- pypi: skip -->` and `<!-- pypi: end skip -->` (the mermaid diagram, which
    PyPI cannot draw) is left out.
    """
    text = _PYPI_SKIP.sub("", (repo / "README.md").read_text(encoding="utf-8"))
    text = _RELATIVE_LINK.sub(lambda m: f"{m[1]}{_absolute(m[2])}{m[3]}", text)
    text = _RELATIVE_ATTR.sub(
        lambda m: f"{m[1]}{f'{RAW}/{m[3]}' if m[2] == 'src' else _absolute(m[3])}{m[4]}", text
    )
    note = "<!-- Written by scripts/gen_docs.py from the repository's README.md; edit that one. -->\n"
    return note + text


def updated(repo: Path = REPO) -> dict[Path, tuple[str, str]]:
    """Each generated file or file with a generated part: (as it is, as it should be)."""
    readme = repo / "python" / "README.md"
    before = readme.read_text(encoding="utf-8") if readme.exists() else ""
    files: dict[Path, tuple[str, str]] = {readme: (before, pypi_readme(repo))}
    for name, (rel, make) in SECTIONS.items():
        path = repo / rel
        if path not in files:
            text = path.read_text(encoding="utf-8")
            files[path] = (text, text)
        before, after = files[path]
        files[path] = (before, render(after, name, make()))
    return files


def main(argv: list[str] | None = None) -> int:
    args = argparse.ArgumentParser(description="Write the generated parts of the docs.")
    args.add_argument("--check", action="store_true", help="exit 1 if a generated part is out of date")
    check = args.parse_args(argv).check
    stale = []
    for path, (before, after) in updated().items():
        if before == after:
            continue
        stale.append(path.relative_to(REPO))
        if not check:
            path.write_text(after, encoding="utf-8")
    if check and stale:
        print(
            "out of date (run: .venv/bin/python scripts/gen_docs.py):",
            *stale,
            sep="\n  ",
        )
        return 1
    print("written:" if stale else "up to date", *stale, sep="\n  " if stale else "")
    return 0


if __name__ == "__main__":
    sys.exit(main())
