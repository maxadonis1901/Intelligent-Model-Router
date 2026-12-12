"""Commands that score and route prompts, and read back what was decided.

imr route   where one prompt would go, and why
imr score   what the model says about one prompt
imr test    many prompts from a file, with the share per model
imr why     one logged decision, step by step
imr report  what routing did over the last days, and what it saved
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING, Any

from intelligent_model_router.cli.base import USAGE, CliError, Ctx
from intelligent_model_router.cli.output import bar, money, percent, shorten, table
from intelligent_model_router.cli.terminal import stdin_has_text

if TYPE_CHECKING:
    from intelligent_model_router.config import LoadedConfig
    from intelligent_model_router.engine import Score
    from intelligent_model_router.router import Route

MODEL_SIZE = "about 840 MB"


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser("route", help="where a prompt would go, and why", description=route.__doc__)
    _prompt_args(p)
    p.add_argument("--json", action="store_true", help="print the decision as JSON (a stable format)")
    p.add_argument("-v", "--verbose", action="store_true", help="show every step of the decision")
    p.add_argument("--pin", metavar="MODEL", help="send it to this model whatever it scores")
    p.add_argument(
        "--context-tokens", type=int, metavar="N", help="the conversation's size so far, in tokens"
    )
    p.add_argument("--fail-open", action="store_true", help="if the model cannot run, use your default model")
    p.set_defaults(run=route)

    p = sub.add_parser("score", help="the type and complexity of a prompt", description=score.__doc__)
    _prompt_args(p)
    p.add_argument("--json", action="store_true", help="print the score as JSON")
    p.set_defaults(run=score)

    p = sub.add_parser("test", help="route every prompt in a file (one per line)", description=test.__doc__)
    p.add_argument("file", help="a text file with one prompt per line, or - for stdin")
    p.add_argument("--json", action="store_true", help="one JSON decision per line")
    p.set_defaults(run=test)

    p = sub.add_parser("why", help="explain a logged decision", description=why.__doc__)
    p.add_argument("id", nargs="?", help="the decision's id, or its first characters (default: the last one)")
    p.add_argument("--json", action="store_true", help="print the record as JSON")
    p.set_defaults(run=why)

    p = sub.add_parser("report", help="what routing did and saved", description=report.__doc__)
    p.add_argument("--days", type=float, default=7, help="how far back to look (default: 7)")
    p.add_argument("--json", action="store_true", help="print the figures as JSON")
    p.set_defaults(run=report)


def _prompt_args(p: argparse.ArgumentParser) -> None:
    p.add_argument("prompt", nargs="*", help="the prompt (or give -f FILE, or pipe it in)")
    p.add_argument("-f", "--file", metavar="FILE", help="read the prompt from a file")


def read_prompt(ctx: Ctx, args: argparse.Namespace) -> str:
    """The prompt from the arguments, a file, or stdin, in that order."""
    if args.prompt and args.file:
        raise CliError("give the prompt as words or with -f, not both", USAGE)
    if args.prompt == ["-"]:  # the usual way to say "read stdin", as -f - and imr test - take it
        text = ctx.inp.read()
    elif args.prompt:
        text = " ".join(args.prompt)
    elif args.file:
        text = _read_text(args.file, ctx)
    elif stdin_has_text(ctx.inp):
        text = ctx.inp.read()
    else:
        raise CliError("give a prompt", USAGE, hint='imr route "fix the navbar overlap", or pipe one in')
    if not text.strip():
        raise CliError(
            "the prompt is empty", USAGE, hint='imr route "fix the navbar overlap", or pipe one in'
        )
    return text


def _read_text(name: str, ctx: Ctx) -> str:
    if name == "-":
        return ctx.inp.read()
    path = Path(name).expanduser()
    if not path.is_absolute():
        path = ctx.cwd / path
    try:
        return path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise CliError(f"{name}: no such file", USAGE) from None
    except (OSError, UnicodeDecodeError) as err:
        raise CliError(f"{name}: cannot be read ({err})", USAGE) from None


def ensure_model(ctx: Ctx, config: LoadedConfig) -> None:
    """Download the model first if it is not here yet, with a progress bar, so a first run says why it
    is slow. Raises ModelError (exit 4) when it cannot be had.
    """
    from intelligent_model_router.engine import ModelSource, engine_kind, is_cached, resolve
    from intelligent_model_router.engine.remote import scorer_of

    if engine_kind() == "fake" or scorer_of(config) != "local":
        return
    source = ModelSource.from_config(config["model_source"])
    if is_cached(source) is None:
        ctx.note(f"Downloading the model ({MODEL_SIZE}, once; it then works offline)…")
        resolve(source, progress=True)


# ---------------------------------------------------------------------------------- route, score


def route(ctx: Ctx, args: argparse.Namespace) -> int:
    """Where a prompt would go with your settings, and why. With the local scorer nothing is sent anywhere;
    with jev or the Decisions API the prompt is sent to be scored, as it would be when routed."""
    text = read_prompt(ctx, args)
    config = ctx.config()
    if args.pin and args.pin not in _known(config):
        raise CliError(f"no model named '{args.pin}'", USAGE, hint=_known_hint(config, args.pin))
    ensure_model(ctx, config)
    router = ctx.router(config=config, fail_open=args.fail_open, log=False)
    result = router.route(text, context_tokens=args.context_tokens, pin=args.pin)
    if args.json:
        ctx.say(json.dumps(result.as_dict(), ensure_ascii=False))
        return 0
    show_route(ctx, result, verbose=args.verbose)
    return 0


def show_route(ctx: Ctx, r: Route, *, verbose: bool = False) -> None:
    s = ctx.style
    effort = f", effort {r.effort}" if r.effort else ""
    ctx.say(f"{s.bold(s.accent(r.model))}  {s.dim(f'({r.model_id}{effort})')}")
    facts = []
    if r.type:
        facts.append(f"{_words(r.type)} {s.dim(percent(r.type_confidence) + ' sure')}")
    if r.score is not None:
        facts.append(f"{r.level} {r.score:.2f}")
    if r.cut:
        facts.append(s.warn("long prompt: start and end read"))
    if r.unsure:
        facts.append(s.warn("unsure of the level"))
    if facts:
        ctx.say("  " + " · ".join(facts))
    ctx.say(f"  {s.dim('why')} {r.reason}")
    if r.error:
        ctx.say(f"  {s.warn('the model could not run:')} {r.error}")
    if verbose:
        for n, step in enumerate(r.steps, 1):
            mark = s.dim("·") if not step.changed else str(n)
            ctx.say(f"  {mark:>2} {step.stage:<9} {step.model:<8} {s.dim(step.why)}")


def score(ctx: Ctx, args: argparse.Namespace) -> int:
    """What the model says about a prompt: its type, its complexity from 0 to 1, and how sure it is."""
    text = read_prompt(ctx, args)
    config = ctx.config()
    ensure_model(ctx, config)
    result = ctx.router(config=config, log=False).score(text)
    if args.json:
        ctx.say(json.dumps(result.as_dict(), ensure_ascii=False))
        return 0
    show_score(ctx, result)
    return 0


def show_score(ctx: Ctx, sc: Score) -> None:
    from intelligent_model_router.engine import BAND_NAMES

    s = ctx.style
    rows = [
        ["type", f"{_words(sc.type)}  {s.dim(percent(sc.type_confidence) + ' sure')}"],
        ["complexity", f"{sc.complexity:.2f}  {s.accent(bar(sc.complexity))}  {sc.band}"],
    ]
    if sc.level_probabilities:
        levels = " · ".join(
            f"{name} {percent(p)}" for name, p in zip(BAND_NAMES, sc.level_probabilities, strict=False)
        )
        sure = sc.complexity_confidence
        rows.append(["levels", levels + (s.dim(f"  (sureness {sure:.2f})") if sure is not None else "")])
    rows.append(["long", "yes: the start and the end were read" if sc.cut else "no"])
    ctx.say(table(rows))


# ---------------------------------------------------------------------------------- test


def test(ctx: Ctx, args: argparse.Namespace) -> int:
    """Route every prompt in a file, one per line (blank lines and lines starting with # are skipped).

    Shows where each would go and the share per model, to try settings before using them. Nothing is
    logged or sent.
    """
    text = _read_text(args.file, ctx)
    prompts = [
        line.strip() for line in text.splitlines() if line.strip() and not line.lstrip().startswith("#")
    ]
    if not prompts:
        raise CliError(f"{args.file}: no prompts (one per line; # starts a comment)", USAGE)
    config = ctx.config()
    ensure_model(ctx, config)
    routes = ctx.router(config=config, log=False).route_many(prompts)
    if args.json:
        for p, r in zip(prompts, routes, strict=True):
            ctx.say(json.dumps({"prompt": p, **r.as_dict()}, ensure_ascii=False))
        return 0
    rows = [
        [r.model, f"{r.score:.2f}" if r.score is not None else "-", r.level or "-", shorten(p, 60)]
        for p, r in zip(prompts, routes, strict=True)
    ]
    ctx.say(table(rows, ["model", "score", "level", "prompt"], right=[1]))
    ctx.say()
    _shares(ctx, Counter(r.model for r in routes), len(routes), _order(config))
    ctx.say(
        ctx.style.dim(
            f"profile {config.profile}; try another with: imr test {args.file} after imr profile use NAME"
        )
    )
    return 0


def _shares(ctx: Ctx, counts: Counter, total: int, order: list[str]) -> None:
    names = [m for m in dict.fromkeys(order) if m in counts] + sorted(m for m in counts if m not in order)
    rows = [
        [m, f"{counts[m]}", percent(counts[m] / total), ctx.style.accent(bar(counts[m] / total))]
        for m in names
    ]
    ctx.say(table(rows, right=[1, 2]))


def _order(config: LoadedConfig) -> list[str]:
    from intelligent_model_router.config import model_table

    return model_table(config.data).names()


# ---------------------------------------------------------------------------------- why, report


def _log(ctx: Ctx, config: LoadedConfig):
    from intelligent_model_router.log import DecisionLog, default_path

    path = config["log"]["path"] or default_path(ctx.env)
    return DecisionLog(path)


def _log_hint(config: LoadedConfig) -> str | None:
    if config["log"]["enabled"] or config.get("mode") == "shadow":
        return None
    return "the decision log is off; turn it on with: imr config set log.enabled true"


def why(ctx: Ctx, args: argparse.Namespace) -> int:
    """Explain one decision from the log: the prompt's score and each step that chose the model."""
    config = ctx.config()
    log = _log(ctx, config)
    if args.id:
        try:
            record = log.find(args.id)
        except ValueError as err:
            raise CliError(str(err), USAGE) from None
    else:
        record = next(iter(reversed(list(log.records()))), None)
    if record is None:
        what = f"no decision with id '{args.id}'" if args.id else "no decisions logged yet"
        raise CliError(what, hint=_log_hint(config) or f"the log is {log.path}")
    if args.json:
        ctx.say(json.dumps(record, ensure_ascii=False))
        return 0
    s = ctx.style
    ctx.say(
        f"{s.bold(record.get('model', '?'))}  {s.dim(record.get('id', ''))}  {s.dim(record.get('time', ''))}"
    )
    if record.get("prompt"):
        ctx.say(f"  {s.dim('prompt')} {shorten(record['prompt'], 100)}")
    facts = (
        [f"{_words(record['type'])} {percent(record.get('type_confidence'))} sure"]
        if record.get("type")
        else []
    )
    if record.get("score") is not None:
        facts.append(f"{record.get('level')} {record['score']:.2f}")
    for flag, word in (
        ("cut", "long prompt"),
        ("unsure", "unsure"),
        ("followup", "follow-up"),
        ("kept", "kept"),
    ):
        if record.get(flag):
            facts.append(word)
    if facts:
        ctx.say("  " + " · ".join(facts))
    ctx.say(f"  {s.dim('why')} {record.get('reason', '')}")
    for n, step in enumerate(record.get("steps") or [], 1):
        mark = str(n) if step.get("changed", True) else "·"
        ctx.say(
            f"  {mark:>2} {step.get('stage', ''):<9} {step.get('model', ''):<8} {s.dim(step.get('why', ''))}"
        )
    usage = [u for u in log.records("usage") if u.get("decision") == record.get("id")]
    if usage:
        costs = [None if u.get("api") else _cost(config, u, u.get("model")) for u in usage]
        cost = money(sum(c for c in costs if c is not None)) if None not in costs else "cost unknown"
        if any(u.get("api") for u in usage):
            cost = f"through the {usage[0]['api']} proxy, not priced"
        ctx.say(f"  {s.dim('replies')} {len(usage)} · {cost}")
    return 0


def report(ctx: Ctx, args: argparse.Namespace) -> int:
    """What routing did over the last days: the share per model, level and type, the estimated saving
    against the model Claude Code asked for, and the decisions worth a look.

    In shadow mode, nothing was changed; the report says what routing would have done and saved.
    """
    if args.days <= 0:
        raise CliError("--days must be above 0", USAGE)
    config = ctx.config()
    log = _log(ctx, config)
    since = datetime.now(UTC) - timedelta(days=args.days)
    decisions = [r for r in log.records() if _when(r) is None or _when(r) >= since]  # type: ignore[operator]
    ids = {r.get("id") for r in decisions}
    usage = [u for u in log.records("usage") if u.get("decision") in ids]
    figures = _figures(config, decisions, usage)
    if args.json:
        ctx.say(json.dumps({"days": args.days, **figures}, ensure_ascii=False))
        return 0
    s = ctx.style
    if not decisions:
        ctx.say(f"No decisions in the last {_days(args.days)}.")
        hint = _log_hint(config)
        ctx.say(s.dim(hint or f"The log is {log.path}; decisions appear there as you use imr claude."))
        return 0
    shadow = figures["shadow"]
    title = "What routing would have done" if shadow else "What routing did"
    ctx.say(s.bold(f"{title}, last {_days(args.days)}: {len(decisions)} prompts"))
    for label, key in (
        ("model", "models"),
        ("level", "levels"),
        ("type", "types"),
        ("decided by", "decided_by"),
    ):
        counts = Counter(figures[key])
        order = _order(config) if key == "models" else [*_level_order(), *sorted(counts)]
        ctx.say()
        ctx.say(s.dim(label))
        _shares(
            ctx,
            Counter({k if key != "types" else _words(k): v for k, v in counts.most_common(8)}),
            len(decisions),
            order,
        )
    ctx.say()
    saving = figures["saving"]
    if saving["replies"]:
        verb = "would have cost" if shadow else "cost"
        ctx.say(
            f"Replies {verb} about {money(saving['routed'])}; at the models Claude Code asked for, "
            f"{money(saving['asked'])}."
        )
        diff = saving["asked"] - saving["routed"]
        word = "saving" if diff >= 0 else "extra"
        ctx.say(
            s.bold(f"Estimated {word}: {money(abs(diff))}")
            + s.dim(f"  ({percent(abs(diff) / saving['asked']) if saving['asked'] else '-'})")
        )
        ctx.say(s.dim("Estimated from list prices and each reply's token counts; your bill is the measure."))
    elif not saving["other_api"]:
        ctx.say(s.dim("No reply sizes logged yet, so no cost estimate (they come from the proxy)."))
    if saving["other_api"]:
        n = saving["other_api"]
        ctx.say(
            s.dim(
                f"{n} {'reply' if n == 1 else 'replies'} through the OpenAI-style proxy "
                f"{'is' if n == 1 else 'are'} not in the estimate: imr knows Claude's prices only."
            )
        )
    if figures["check"]:
        ctx.say()
        ctx.say(s.dim("worth a look (imr why ID):"))
        for item in figures["check"][:10]:
            ctx.say(f"  {item['id'][:8]}  {item['model']:<8} {item['why']}")
    return 0


def _figures(config: LoadedConfig, decisions: list[dict], usage: list[dict]) -> dict[str, Any]:
    by_id = {r.get("id"): r for r in decisions}
    routed, asked, priced, other_api = 0.0, 0.0, 0, 0
    for u in usage:
        if u.get("api"):
            other_api += 1  # another provider's reply (the OpenAI-style proxy): its prices are not known
            continue
        if not u.get("asked"):
            continue  # logged before the proxy noted what was asked for
        # In shadow mode the reply came from the model asked for; routing's choice is in the decision.
        model = by_id.get(u.get("decision"), {}).get("model") if u.get("shadow") else u.get("model")
        a, b = _cost(config, u, model), _cost(config, u, u.get("asked"))
        if a is None or b is None:
            continue  # a model with no price
        routed, asked, priced = routed + a, asked + b, priced + 1
    check = []
    for r in decisions:
        reasons = []
        if r.get("unsure"):
            reasons.append("unsure of the level")
        if r.get("cut"):
            reasons.append("long prompt, start and end read")
        if r.get("fell_back_from"):
            reasons.append(f"{r['fell_back_from']} was not available")
        if r.get("error"):
            reasons.append("the model could not run")
        if reasons:
            check.append({"id": r.get("id", ""), "model": r.get("model", ""), "why": "; ".join(reasons)})
    return {
        "prompts": len(decisions),
        "shadow": any(u.get("shadow") for u in usage) or config.get("mode") == "shadow",
        "models": [r.get("model") for r in decisions],
        "levels": [r.get("level") or "no score" for r in decisions],
        "types": [r.get("type") or "no score" for r in decisions],
        "decided_by": [r.get("decided_by") or "?" for r in decisions],
        "saving": {
            "replies": priced,
            "routed": round(routed, 6),
            "asked": round(asked, 6),
            "other_api": other_api,
        },
        "check": check,
    }


def _cost(config: LoadedConfig, usage: dict, model: object) -> float | None:
    """Dollars for one reply's tokens at `model`'s list prices; None when the model has no price."""
    from intelligent_model_router.config import model_table

    price = model_table(config.data).get(str(model)).price
    if price is None:
        return None
    return price.cost(
        int(usage.get("input_tokens") or 0),
        int(usage.get("output_tokens") or 0),
        int(usage.get("cache_read_input_tokens") or 0),
        int(usage.get("cache_creation_input_tokens") or 0),
    )


def _when(record: dict) -> datetime | None:
    try:
        return datetime.fromisoformat(str(record.get("time", "")).replace("Z", "+00:00"))
    except ValueError:
        return None


def _level_order() -> list[str]:
    from intelligent_model_router.engine import BAND_NAMES

    return list(BAND_NAMES)


def _days(days: float) -> str:
    return "day" if days == 1 else f"{days:g} days"


def _words(name: str) -> str:
    return name.replace("_", " ")


def _known(config: LoadedConfig) -> list[str]:
    return _order(config)


def _known_hint(config: LoadedConfig, name: str) -> str:
    import difflib

    names = _known(config)
    close = difflib.get_close_matches(name, names, n=1)
    found = f"did you mean {close[0]}? " if close else ""
    return f"{found}models: {', '.join(names)} (add one with imr config set models.NAME.id ID)"
