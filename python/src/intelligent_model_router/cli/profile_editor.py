"""Make your own profile: a full-screen editor where you shape how prompts are shared between models.

The tiers are one bar, from the easiest prompts on the left to the hardest on the right. Pick a tier,
move its edge with the arrow keys, change its model, add or remove tiers, and set the floor for
security prompts, what happens when the router is unsure and the model used when it cannot run. Each
key redraws the cost against sending everything to Opus, where a balanced mix of prompts goes, and
where five sample prompts go.

The state (`Draft`), the drawing (`draw`) and the key loop (`run`) are apart, so each is tested without
a terminal. Without a terminal that reads single keys, `ask_in_lines` asks the same things as lines.
"""

from __future__ import annotations

import copy
import shutil
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from intelligent_model_router.cli.output import Style, plain, shorten, width
from intelligent_model_router.config import LoadedConfig, Profile, builtin_profiles, shares

MAX_TIERS = 8
UNSURE_WORDS = {
    "escalate": "one tier up",
    "default": "the default model",
    "none": "keep the tier's model",
}
COLOURS = {"haiku": "green", "sonnet": "blue", "opus": "magenta", "fable": "yellow"}
SPARE_COLOURS = ("cyan", "red")
FILLS = ("█", "▓", "▒", "░")  # told apart without colour too


# ------------------------------------------------------------------------------------ the state


@dataclass
class Draft:
    """A profile being made. Tier shares are whole percents that add up to 100."""

    models: tuple[str, ...]  # every model to choose from, weakest first
    tiers: list[list[Any]]  # [[model, percent], ...], easiest prompts first
    security: str | None
    default: str
    unsure: str
    other_types: dict  # type settings other than the security floor, kept as they were
    based_on: str  # the label of the profile this started from
    selected: int = 0
    note: str = ""
    _start: dict = field(default_factory=dict, repr=False)

    @classmethod
    def start(cls, profile: Profile, models: Sequence[str]) -> Draft:
        cfg = profile.config
        types = copy.deepcopy(cfg.get("types") or {})
        security = None
        if set(types.get("security") or {}) == {"min_model"}:
            security = types.pop("security")["min_model"]
        names = tuple(models)
        for model, _ in shares(cfg["tiers"]):
            if model not in names:
                names = (*names, model)
        draft = cls(
            models=names,
            tiers=[[m, p] for m, p in zip(_models(cfg), whole_percents(cfg["tiers"]), strict=True)],
            security=security,
            default=cfg["default_model"],
            unsure=(cfg.get("unsure") or {}).get("action", "escalate"),
            other_types=types,
            based_on=profile.label,
        )
        draft._start = draft._snapshot()
        return draft

    def _snapshot(self) -> dict:
        keys = ("tiers", "security", "default", "unsure", "other_types", "based_on")
        return {k: copy.deepcopy(getattr(self, k)) for k in keys}

    def config(self) -> dict:
        """The profile's settings, as a profile file holds them."""
        types = copy.deepcopy(self.other_types)
        if self.security:
            types["security"] = {"min_model": self.security}
        return {
            "tiers": [{"share": round(p / 100, 4), "model": m} for m, p in self.tiers],
            "types": types,
            "default_model": self.default,
            "unsure": {"action": self.unsure},
        }

    # ------------------------------------------------------------------------------- changes

    def press(self, key: str) -> str | None:
        """Apply one key. Returns 'done', 'cancel', or None to go on."""
        self.note = ""
        actions: dict[str, Callable[[], Any]] = {
            "right": lambda: self.move(1),
            "l": lambda: self.move(1),
            "left": lambda: self.move(-1),
            "h": lambda: self.move(-1),
            "]": lambda: self.move(5),
            "L": lambda: self.move(5),
            "[": lambda: self.move(-5),
            "H": lambda: self.move(-5),
            "down": lambda: self.pick(1),
            "j": lambda: self.pick(1),
            "tab": lambda: self.pick(1),
            "up": lambda: self.pick(-1),
            "k": lambda: self.pick(-1),
            "m": lambda: self.cycle_model(1),
            " ": lambda: self.cycle_model(1),
            "M": lambda: self.cycle_model(-1),
            "+": self.add,
            "a": self.add,
            "=": self.add,
            "-": self.remove,
            "x": self.remove,
            "backspace": self.remove,
            "s": self.cycle_security,
            "d": self.cycle_default,
            "u": self.cycle_unsure,
            "p": self.next_preset,
            "r": self.reset,
        }
        if key == "enter":
            return "done"
        if key in ("esc", "q", "ctrl-c", "eof"):
            return "cancel"
        if key.isascii() and key.isdigit() and 1 <= int(key) <= len(self.tiers):
            self.selected = int(key) - 1
        elif key in actions:
            actions[key]()
        return None

    def pick(self, step: int) -> None:
        self.selected = (self.selected + step) % len(self.tiers)

    def move(self, step: int) -> None:
        """Move the selected tier's edge right (step > 0) or left: its right edge, or for the last tier
        its left one. The tiers on either side stay at 1% or more."""
        n = len(self.tiers)
        if n == 1:
            self.note = "One tier takes every prompt. Press + to add another."
            return
        a = min(self.selected, n - 2)
        b = a + 1
        step = max(min(step, self.tiers[b][1] - 1), 1 - self.tiers[a][1])
        if step == 0:
            self.note = "A tier keeps at least 1%. Press - to remove it."
            return
        self.tiers[a][1] += step
        self.tiers[b][1] -= step

    def cycle_model(self, step: int) -> None:
        tier = self.tiers[self.selected]
        tier[0] = _next(self.models, tier[0], step)

    def add(self) -> None:
        """Split the selected tier in two; the new half, on the harder side, gets the next model up."""
        if len(self.tiers) >= MAX_TIERS:
            self.note = f"{MAX_TIERS} tiers at most."
            return
        model, pct = self.tiers[self.selected]
        if pct < 2:
            self.note = "This tier is too thin to split; widen it first."
            return
        stronger = self.models[min(self.models.index(model) + 1, len(self.models) - 1)]
        self.tiers[self.selected][1] = pct - pct // 2
        self.tiers.insert(self.selected + 1, [stronger, pct // 2])
        self.selected += 1

    def remove(self) -> None:
        """Remove the selected tier; its prompts go to the tier on its left (the right, for the first)."""
        if len(self.tiers) == 1:
            self.note = "A profile needs at least one tier."
            return
        _, pct = self.tiers.pop(self.selected)
        into = self.selected - 1 if self.selected > 0 else 0
        self.tiers[into][1] += pct
        self.selected = into

    def cycle_security(self) -> None:
        choices: list[str | None] = [None, *self.models]
        at = choices.index(self.security) if self.security in choices else 0  # a model no longer listed
        self.security = choices[(at + 1) % len(choices)]

    def cycle_default(self) -> None:
        self.default = _next(self.models, self.default, 1)

    def cycle_unsure(self) -> None:
        self.unsure = _next(tuple(UNSURE_WORDS), self.unsure, 1)

    def next_preset(self) -> None:
        built = list(builtin_profiles().values())
        labels = [p.label for p in built]
        at = labels.index(self.based_on) + 1 if self.based_on in labels else 0
        fresh = Draft.start(built[at % len(built)], self.models)
        start = self._start
        self.__dict__.update(fresh.__dict__)
        self._start = start

    def reset(self) -> None:
        for key, value in copy.deepcopy(self._start).items():
            setattr(self, key, value)
        self.selected = min(self.selected, len(self.tiers) - 1)

    def warnings(self) -> list[str]:
        """Choices that work but are likely a slip."""
        out = []
        for (low, _), (high, _) in zip(self.tiers, self.tiers[1:], strict=False):
            if self.models.index(high) < self.models.index(low):
                out.append(f"{high} comes after {low}: harder prompts would go to a weaker model")
        return out


def _models(cfg: Mapping[str, Any]) -> list[str]:
    return [m for m, _ in shares(cfg["tiers"])]


def _next(options: Sequence[str], current: str, step: int) -> str:
    at = options.index(current) if current in options else -step
    return options[(at + step) % len(options)]


def whole_percents(tiers: list[dict]) -> list[int]:
    """Each tier's share as a whole percent, at least 1, adding up to exactly 100."""
    exact = [s * 100 for _, s in shares(tiers)]
    out = [max(1, int(x)) for x in exact]
    order = sorted(range(len(exact)), key=lambda i: exact[i] - int(exact[i]), reverse=True)
    i = 0
    while sum(out) < 100:
        out[order[i % len(order)]] += 1
        i += 1
    while sum(out) > 100:
        big = max(range(len(out)), key=lambda j: out[j])
        out[big] -= 1
    return out


# ------------------------------------------------------------------------------------ preview


@dataclass(frozen=True)
class Preview:
    cost: float | None  # against sending everything to Opus
    mix: dict[str, float]  # where a balanced mix of prompts goes
    routes: list[tuple[str, str]]  # (prompt, model) for each sample
    problem: str = ""


class Previewer:
    """Works out what a draft does, with the rest of your settings as they are."""

    def __init__(self, base: Mapping[str, Any], samples: Mapping[str, Any] | None = None):
        self.base = base
        self.samples = samples or {}

    def __call__(self, draft: Draft) -> Preview:
        from intelligent_model_router.config import check
        from intelligent_model_router.policy import Policy
        from intelligent_model_router.ui.app import balanced_mix, relative_cost

        data = copy.deepcopy(dict(self.base))
        cfg = draft.config()
        data.update({k: cfg[k] for k in ("tiers", "types", "default_model")})
        data["unsure"] = {**data.get("unsure", {}), **cfg["unsure"]}
        problems = check(data)
        if problems:
            return Preview(None, {}, [], problems[0])
        try:
            policy = Policy(LoadedConfig(data))
            mix = balanced_mix(policy)
            routes = [(text, policy.decide(score, text).model) for text, score in self.samples.items()]
        except Exception as err:  # noqa: BLE001 - the editor shows it and lets you fix it
            return Preview(None, {}, [], str(err))
        return Preview(relative_cost(policy, mix), mix, routes)


# ------------------------------------------------------------------------------------ drawing


def colour_of(model: str, models: Sequence[str]) -> str:
    if model in COLOURS:
        return COLOURS[model]
    spare = [m for m in models if m not in COLOURS]
    return SPARE_COLOURS[spare.index(model) % len(SPARE_COLOURS)] if model in spare else "cyan"


def cells(percents: Sequence[int], size: int) -> list[int]:
    """How many columns each tier gets in a bar `size` wide: at least one each, `size` in all."""
    n = len(percents)
    ends, total = [], 0
    for p in percents:
        total += p
        ends.append(round(total * size / 100))
    for i in range(n):  # every tier at least one column, and room left for those after it
        low = (ends[i - 1] if i else 0) + 1
        ends[i] = min(max(ends[i], low), size - (n - 1 - i))
    return [e - (ends[i - 1] if i else 0) for i, e in enumerate(ends)]


def draw(draft: Draft, preview: Preview, style: Style, columns: int, rows: int = 40) -> list[str]:
    """The editor's screen as lines."""
    size = max(min(columns - 4, 76), 24)
    pad = "  "
    out = [
        pad + style.bold("Make your own profile") + style.dim(f"   starting from {draft.based_on}"),
        "",
    ]

    # the bar ------------------------------------------------------------------------------
    hint = "easiest prompts"
    right = "hardest prompts"
    gap = max(size - len(hint) - len(right) - 2, 1)
    out.append(pad + style.dim(f"{hint} {'─' * gap} {right}"))
    widths = cells([p for _, p in draft.tiers], size)
    bar, marks = [], []
    for i, ((model, _), w) in enumerate(zip(draft.tiers, widths, strict=True)):
        fill = "█" if style.enabled else FILLS[i % len(FILLS)]
        bar.append(
            style(fill * w, colour_of(model, draft.models), *(["bold"] if i == draft.selected else []))
        )
        marks.append(("▔" * w) if i == draft.selected else " " * w)
    out.append(pad + "".join(bar))
    out.append(pad + style.accent("".join(marks)))
    legend = []
    for i, (model, pct) in enumerate(draft.tiers):
        text = f"{model} {pct}%"
        if i == draft.selected:
            legend.append(style.accent("❯ ") + style.bold(text))
        else:
            legend.append("  " + style(text, colour_of(model, draft.models)))
    out.append(pad + _fit("  ".join(legend), size + 2))
    out.append("")

    # what it does ----------------------------------------------------------------------------
    if preview.problem:
        out.append(pad + style.bad("✗ " + shorten(preview.problem, size - 2)))
    else:
        if preview.cost is not None:
            meter = max(6, min(24, size - 17 - 49))
            full = round(min(preview.cost, 1.0) * meter)
            gauge = style.warn("█" * full) + style.dim("░" * (meter - full))
            saving = 1 - preview.cost
            words = f"{preview.cost * 100:.0f}% of sending everything to Opus"
            words += style.ok(f"  saves {saving * 100:.0f}%") if saving > 0.005 else ""
            out.append(pad + f"{'Cost':<17}{gauge} {words}")
        mix = "  ".join(
            style(f"{m} {s * 100:.0f}%", colour_of(m, draft.models))
            for m, s in sorted(preview.mix.items(), key=lambda kv: _rank(draft.models, kv[0]))
        )
        out.append(pad + f"{'A balanced mix':<17}{mix}")
    out.append("")

    # the settings beside the tiers ------------------------------------------------------------
    floor = f"at least {draft.security}" if draft.security else "routed like any other"
    out.append(pad + f"{'Security prompts':<17}{style.bold(floor)}  {style.dim('s')}")
    out.append(pad + f"{'When unsure':<17}{style.bold(UNSURE_WORDS[draft.unsure])}  {style.dim('u')}")
    out.append(pad + f"{'If it cannot run':<17}{style.bold(draft.default)}  {style.dim('d')}")
    if draft.other_types:
        from intelligent_model_router.profile_files import type_text

        kept = "; ".join(f"{n} {type_text(s)}" for n, s in draft.other_types.items())
        out.append(pad + style.dim(_fit(f"{'Also kept':<17}{kept}", size)))

    samples = []
    if preview.routes:
        samples.append("")
        samples.append(pad + style.bold("Five prompts, where they go"))
        for text, model in preview.routes:
            tag = style(f"{model:<8}", colour_of(model, draft.models))
            samples.append(pad + "  " + tag + shorten(text, size - 10))

    foot = [""]
    for warning in draft.warnings():
        foot.append(pad + style.warn("⚠ " + warning))
    if draft.note:
        foot.append(pad + style.warn(draft.note))
    keys = [
        ("←→", "move the edge"),
        ("↑↓", "pick a tier"),
        ("m", "model"),
        ("+", "add a tier"),
        ("-", "remove it"),
        ("p", "start from another profile"),
        ("r", "undo all"),
        ("enter", "save"),
        ("esc", "cancel"),
    ]
    foot += _wrap_keys(keys, style, size, pad)

    if len(out) + len(samples) + len(foot) <= rows:
        out += samples
    return out + foot


def _rank(models: Sequence[str], model: str) -> int:
    return models.index(model) if model in models else len(models)


def _wrap_keys(keys: Sequence[tuple[str, str]], style: Style, size: int, pad: str) -> list[str]:
    lines, line = [], ""
    for key, what in keys:
        part = f"{style.accent(key)} {style.dim(what)}"
        if line and width(plain(line)) + 3 + width(plain(part)) > size:
            lines.append(pad + line)
            line = ""
        line = f"{line}   {part}" if line else part
    if line:
        lines.append(pad + line)
    return lines


def _fit(text: str, size: int) -> str:
    return text if width(text) <= size else shorten(plain(text), size)


# ----------------------------------------------------------------------------------- the loop


def run(
    draft: Draft,
    preview: Callable[[Draft], Preview],
    *,
    out: Any,
    read_key: Callable[[], str],
    style: Style,
    size: Callable[[], tuple[int, int]] = lambda: tuple(shutil.get_terminal_size((80, 24))),  # type: ignore[return-value]
) -> Draft | None:
    """Show the editor on the terminal's other screen until Enter (the draft) or Esc (None).

    The screen you were on comes back as it was."""
    out.write("\x1b[?1049h\x1b[?25l")
    try:
        while True:
            columns, rows = size()
            lines = draw(draft, preview(draft), style, columns, rows)
            out.write("\x1b[H" + "".join(f"{line}\x1b[K\n" for line in lines) + "\x1b[J")
            out.flush()
            result = draft.press(read_key())
            if result == "done":
                return draft
            if result == "cancel":
                return None
    finally:
        out.write("\x1b[?25h\x1b[?1049l")
        out.flush()
