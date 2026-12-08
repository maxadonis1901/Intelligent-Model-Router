"""imr profile: pick a profile, make your own, and share it with your other computers.

imr profile list              the profiles, yours too, and the one in use
imr profile use NAME          switch to one
imr profile new               make your own in the editor (or: --from NAME to start from that one)
imr profile edit NAME         change one of yours
imr profile share [NAME]      its file and its share code, to use it on another computer
imr profile import SOURCE     add one from a file or a share code (- reads it from stdin)
imr profile remove NAME       delete one of yours
"""

from __future__ import annotations

import argparse
import shutil
import subprocess
from pathlib import Path
from typing import TYPE_CHECKING, Any

from intelligent_model_router.cli.base import USAGE, CliError, Ctx
from intelligent_model_router.cli.output import bar, command_line, percent
from intelligent_model_router.cli.terminal import NoAnswer, Option

if TYPE_CHECKING:
    from intelligent_model_router.config import LoadedConfig, Profile


def register(sub: argparse._SubParsersAction) -> None:
    p = sub.add_parser(
        "profile",
        help="pick a profile, make your own, share it",
        description=__doc__.split("\n\n", 1)[1] if __doc__ else None,
        formatter_class=argparse.RawDescriptionHelpFormatter,
    )
    ps = p.add_subparsers(dest="action", metavar="ACTION")
    q = ps.add_parser("list", help="the profiles, yours too, and the one in use")
    q.set_defaults(run=profile_list)
    q = ps.add_parser("use", help="switch profile (your own tiers and type settings are cleared)")
    q.add_argument("name", help="best-quality, balanced, save-money, max-savings, or one of yours")
    _scope(q)
    q.set_defaults(run=profile_use)
    q = ps.add_parser("new", help="make your own profile in the editor")
    q.add_argument(
        "--from", dest="start", metavar="NAME", help="start from this profile (default: the one in use)"
    )
    q.add_argument("--use", action="store_true", help="switch to it once it is saved")
    _scope(q)
    q.set_defaults(run=profile_new)
    q = ps.add_parser("edit", help="change one of your profiles (a built-in one is copied first)")
    q.add_argument("name")
    q.set_defaults(run=profile_edit)
    q = ps.add_parser("share", help="a profile's file and share code, to use it on another computer")
    q.add_argument("name", nargs="?", help="default: the one in use")
    q.add_argument("--code", action="store_true", help="print only the share code")
    q.add_argument("--copy", action="store_true", help="also put the share code on the clipboard")
    q.set_defaults(run=profile_share)
    q = ps.add_parser("import", help="add a profile from a file or a share code")
    q.add_argument("source", help="a profile file, a share code (imr1....), or - to read it from stdin")
    q.add_argument("--name", help="save it under this name instead")
    q.add_argument("--use", action="store_true", help="switch to it too")
    q.add_argument("--force", action="store_true", help="replace one of yours with the same name")
    _scope(q)
    q.set_defaults(run=profile_import)
    q = ps.add_parser("remove", help="delete one of your profiles")
    q.add_argument("name")
    q.add_argument("--yes", action="store_true", help="do not ask first")
    q.set_defaults(run=profile_remove)
    p.set_defaults(run=profile_list)


def _scope(p: argparse.ArgumentParser) -> None:
    p.add_argument(
        "--project",
        dest="scope",
        action="store_const",
        const="project",
        default="user",
        help="change this folder's shared settings, not your own",
    )


# ------------------------------------------------------------------------------------ list, use


def profile_list(ctx: Ctx, args: argparse.Namespace) -> int:
    from intelligent_model_router import profile_files
    from intelligent_model_router.config import builtin_profiles

    try:
        current = ctx.config().profile
    except Exception:  # settings with a problem still let you see the profiles
        current = None
    s = ctx.style
    mine, broken = profile_files.mine(ctx.env)
    for p in builtin_profiles().values():
        _show(ctx, p, current)
    ctx.say(s.bold("Yours") + s.dim(f"  in {profile_files.folder(ctx.env)}"))
    if not mine and not broken:
        ctx.say(s.dim("  none yet; make one with: imr profile new"))
        ctx.say()
    for p in mine.values():
        _show(ctx, p, current)
    for name, problems in broken.items():
        ctx.say(f"  {s.bad('✗')} {s.bold(name)}  {s.dim('cannot be used until this is fixed:')}")
        for problem in problems:
            ctx.say(f"    {problem}")
        ctx.say()
    ctx.say(s.dim("Switch: imr profile use NAME · make one: imr profile new · share: imr profile share NAME"))
    return 0


def _show(ctx: Ctx, p: Profile, current: str | None) -> None:
    from intelligent_model_router.config import shares

    s = ctx.style
    here = p.name == current
    head = f"{s.accent('❯') if here else ' '} {s.bold(p.label)}  {s.dim(p.name)}"
    ctx.say(head + (s.dim("  (in use)") if here else ""))
    ctx.say(f"    {p.summary}")
    if p.path:
        ctx.say(s.dim(f"    {p.path}"))
    for model, share in shares(p.config["tiers"]):
        ctx.say(f"    {model:<7} {percent(share):>4} {s.accent(bar(share, 30))}")
    ctx.say()


def profile_use(ctx: Ctx, args: argparse.Namespace) -> int:
    name = _known(ctx, args.name)
    switch(ctx, name, args.scope)
    return 0


def switch(ctx: Ctx, name: str, scope: str) -> LoadedConfig:
    """Switch the settings for `scope` to the profile `name` and say so."""
    from intelligent_model_router.cli.settings import save
    from intelligent_model_router.config import PROFILE_KEYS, UNSET, ConfigError, find_profile, read_file
    from intelligent_model_router.config import scope_path as path_of

    try:
        before = read_file(path_of(scope, cwd=ctx.cwd, env=ctx.env))  # type: ignore[arg-type]
    except ConfigError:
        before = {}
    cleared = [k for k in PROFILE_KEYS if k in before]
    _path, loaded = save(ctx, scope, {"profile": name, **dict.fromkeys(PROFILE_KEYS, UNSET)})
    ctx.say(f"Profile: {ctx.style.bold(find_profile(name, ctx.env).label)}")
    if cleared:
        ctx.say(ctx.style.dim(f"Your own {', '.join(cleared)} were cleared, so the profile's apply."))
    return loaded


def _known(ctx: Ctx, text: str) -> str:
    """The name of a profile you can use, from what was typed ('Save money' works too)."""
    import difflib

    from intelligent_model_router import profile_files
    from intelligent_model_router.config import profiles

    every = profiles(ctx.env)
    name = text.strip().lower().replace(" ", "-").replace("_", "-")
    if name in every:
        return name
    by_label = {p.label.lower(): n for n, p in every.items()}
    if text.strip().lower() in by_label:
        return by_label[text.strip().lower()]
    _mine, broken = profile_files.mine(ctx.env)
    if name in broken:
        raise CliError(
            f"your profile '{name}' has problems:\n" + "\n".join(f"  - {p}" for p in broken[name]),
            USAGE,
            hint=f"fix {profile_files.path_for(name, ctx.env)}",
        )
    close = difflib.get_close_matches(name, list(every), n=1)
    hint = (f"did you mean {close[0]}? " if close else "") + "profiles: " + ", ".join(every)
    raise CliError(f"no profile named '{text}'", USAGE, hint=hint)


# ------------------------------------------------------------------------------------ new, edit


def _config_for_profiles(ctx: Ctx) -> LoadedConfig:
    """The settings, or, when only the profile they name is missing or broken here, the same settings
    with the built-in default profile: the way out that error suggests (make or import one) must work."""
    from intelligent_model_router.config import ConfigError, defaults

    try:
        return ctx.config()
    except ConfigError:
        return ctx.config(flags={"profile": defaults()["profile"]})


def profile_new(ctx: Ctx, args: argparse.Namespace) -> int:
    from intelligent_model_router.config import find_profile

    config = _config_for_profiles(ctx)
    start = find_profile(_known(ctx, args.start) if args.start else config.profile, ctx.env)
    made = make_profile(ctx, config, start)
    if made is None:
        return 1
    if args.use or (ctx.interactive and _confirm(ctx, f"Use {made.label} now?", True)):
        switch(ctx, made.name, args.scope)
    else:
        ctx.say(ctx.style.dim(f"Use it with: imr profile use {made.name}"))
    return 0


def profile_edit(ctx: Ctx, args: argparse.Namespace) -> int:
    from intelligent_model_router.config import find_profile

    config = _config_for_profiles(ctx)
    name = _known(ctx, args.name)
    start = find_profile(name, ctx.env)
    made = make_profile(ctx, config, start, editing=start if start.path else None)
    if made is None:
        return 1
    if made.name == config.profile:
        ctx.say(
            ctx.style.dim("It is the profile in use; a running proxy uses the change from the next prompt.")
        )
    else:
        ctx.say(ctx.style.dim(f"Use it with: imr profile use {made.name}"))
    return 0


def make_profile(
    ctx: Ctx, config: LoadedConfig, start: Profile, *, editing: Profile | None = None
) -> Profile | None:
    """Make a profile in the editor, starting from `start`, then ask its name and save it.

    `editing` is one of your profiles being changed: its file is replaced, and a different name typed
    changes only what it is called on screen. Returns the saved profile, or None when you cancelled.
    """
    from intelligent_model_router.cli import profile_editor as editor
    from intelligent_model_router.cli.setup import stored_sample_scores
    from intelligent_model_router.config import model_table

    models = model_table(config.data).names()
    draft = editor.Draft.start(start, models)
    if ctx.term.keys or ctx.term.key_source is not None:
        preview = editor.Previewer(config.data, stored_sample_scores(config))
        with ctx.term.single_keys() as read_key:
            done = editor.run(draft, preview, out=ctx.term.out, read_key=read_key, style=ctx.style)
    else:
        done = _ask_in_lines(ctx, draft)
    if done is None:
        ctx.say(ctx.style.dim("Nothing saved."))
        return None
    return _name_and_save(ctx, done.config(), editing)


def _ask_in_lines(ctx: Ctx, draft: Any) -> Any:
    """The editor's questions as lines, for when single keys cannot be read."""
    from intelligent_model_router.cli.profile_editor import UNSURE_WORDS, whole_percents
    from intelligent_model_router.config import ConfigError, _tier_problems, parse_tiers

    s = ctx.style
    ctx.say(
        s.bold("Your own profile") + s.dim(f"  (starting from {draft.based_on}; Enter keeps what is shown)")
    )

    def tiers_ok(text: str) -> str | None:
        try:
            tiers = parse_tiers(text)
        except ConfigError as err:
            return "; ".join(err.problems)
        unknown = [t["model"] for t in tiers if t["model"] not in draft.models]
        if unknown:
            return f"not a model here: {', '.join(unknown)} (models: {', '.join(draft.models)})"
        problems = _tier_problems(tiers, "tiers")
        return "; ".join(p.split(": ", 1)[-1] for p in problems) or None

    shown = ", ".join(f"{m} {p}%" for m, p in draft.tiers)
    tiers = parse_tiers(ctx.term.ask("Tiers, easiest prompts first:", default=shown, check=tiers_ok))
    draft.tiers = [[t["model"], p] for t, p in zip(tiers, whole_percents(tiers), strict=True)]
    floors = [Option(None, "no floor", "security prompts are routed like any other")]
    floors += [Option(m, f"at least {m}") for m in draft.models]
    at = [None, *draft.models].index(draft.security) if draft.security in draft.models else 0
    draft.security = ctx.term.choose("Security prompts never below:", floors, at)
    unsure = [Option(k, v) for k, v in UNSURE_WORDS.items()]
    draft.unsure = ctx.term.choose(
        "When the router is unsure how hard a prompt is:", unsure, list(UNSURE_WORDS).index(draft.unsure)
    )
    models = [Option(m, m) for m in draft.models]
    at = draft.models.index(draft.default) if draft.default in draft.models else 0
    draft.default = ctx.term.choose("If the router cannot run, use:", models, at)
    return draft


def _name_and_save(ctx: Ctx, cfg: dict, editing: Profile | None) -> Profile:
    from intelligent_model_router import profile_files
    from intelligent_model_router.config import Profile, find_profile

    def name_ok(text: str) -> str | None:
        name = profile_files.slug(text)
        if not name:
            return "give it a name with a letter or a digit in it"
        return profile_files.name_problem(name)

    s = ctx.style
    default = editing.label if editing else None
    while True:
        label = ctx.term.ask("Name it:", default=default, check=name_ok)[:60]
        name = profile_files.slug(label)
        if editing is not None:
            name = editing.name  # the file stays the same, whatever it is called on screen
            break
        try:
            exists = find_profile(name, ctx.env)
        except Exception:  # noqa: BLE001 - none by that name (or a broken file, which is replaced)
            exists = None
        if exists is None or _confirm(ctx, f"You already have {exists.label}. Replace it?", False):
            break
    profile = Profile(name, label.strip(), profile_files.summary_of(cfg), cfg)
    path = profile_files.save(profile, ctx.env)
    ctx.say(f"{s.ok('✓')} Saved {s.bold(profile.label)} to {path}")
    _share_lines(ctx, profile)
    return profile


def _confirm(ctx: Ctx, question: str, default: bool) -> bool:
    try:
        return ctx.term.confirm(question, default=default)
    except NoAnswer:
        return default


# ---------------------------------------------------------------------------------- share, import


def profile_share(ctx: Ctx, args: argparse.Namespace) -> int:
    from intelligent_model_router import profile_files
    from intelligent_model_router.config import find_profile

    name = _known(ctx, args.name) if args.name else ctx.config().profile
    profile = find_profile(name, ctx.env)
    code = profile_files.encode(profile)
    if args.code:
        ctx.say(code)
    else:
        s = ctx.style
        ctx.say(s.bold(profile.label) + (s.dim(f"  {profile.path}") if profile.path else ""))
        ctx.say()
        for line in profile_files.to_text(profile, notes=False).splitlines():
            ctx.say("  " + line)
        ctx.say()
        _share_lines(ctx, profile)
    if args.copy:
        if _copy(ctx, code):
            ctx.note(ctx.estyle.ok("✓") + " the share code is on your clipboard")
        else:
            ctx.warn("no clipboard tool found (pbcopy, clip, wl-copy, xclip or xsel); copy the code above")
    return 0


def _share_lines(ctx: Ctx, profile: Profile) -> None:
    from intelligent_model_router import profile_files

    s = ctx.style
    code = profile_files.encode(profile)
    ctx.say(s.dim("  To use it on another computer, send the file or this code:"))
    ctx.say("    " + s.accent(code))
    ctx.say(s.dim("  and there run: ") + command_line(["imr", "profile", "import", code, "--use"]))


def _copy(ctx: Ctx, text: str) -> bool:
    tools = (
        ["pbcopy"],
        ["clip"],
        ["wl-copy"],
        ["xclip", "-selection", "clipboard"],
        ["xsel", "--clipboard", "--input"],
    )
    for tool in tools:
        found = shutil.which(tool[0], path=ctx.env.get("PATH"))
        if found is None:
            continue
        try:
            subprocess.run(
                [found, *tool[1:]], input=text, text=True, check=True, timeout=5, capture_output=True
            )  # noqa: S603 - a fixed clipboard tool
        except (OSError, subprocess.SubprocessError):
            continue
        return True
    return False


def profile_import(ctx: Ctx, args: argparse.Namespace) -> int:
    profile = import_profile(ctx, args.source, name=args.name, force=args.force)
    if profile is None:
        return 1
    if args.use:
        switch(ctx, profile.name, args.scope)
    else:
        ctx.say(ctx.style.dim(f"Use it with: imr profile use {profile.name}"))
    return 0


def import_profile(ctx: Ctx, source: str, *, name: str | None = None, force: bool = False) -> Profile | None:
    """Read a profile from a file, a share code or stdin ('-'), check it, and save it as one of yours.

    Returns it, or None when you chose not to replace one of yours with the same name.
    """
    from intelligent_model_router import profile_files
    from intelligent_model_router.config import (
        ConfigError,
        Profile,
        check,
        find_profile,
        merge,
        model_name,
        model_table,
        routed_models,
    )

    text, where = _read_source(ctx, source)
    if name is not None:
        given, name = name, profile_files.slug(name)
        if not name:
            raise CliError(f"--name '{given}' has no letters or digits to make a name from", USAGE)
    try:
        profile = profile_files.parse(text, name=name, source=where)
    except ConfigError as err:
        raise _unusable(err.problems) from None

    # It must work with your models as they are here (say, one from your own list under "models").
    data = merge(_config_for_profiles(ctx).data, {"types": None})
    data.update({k: v for k, v in profile.config.items() if k != "unsure"})
    data["unsure"] = {**data["unsure"], **profile.config["unsure"]}
    problems = [f"{where}: {p.split(': ', 1)[-1]}" for p in check(data)]
    names = model_table(data).names()
    for at, model in routed_models(profile.config):
        known, close = model_name(model, data)
        if not known:
            maybe = f"; did you mean {close}?" if close else ""
            problems.append(
                f"{where}: {at}: '{model}' is not one of the models here ({', '.join(names)})"
                f"{maybe} A model of your own can be added first: imr config set models.{model}.id ID"
            )
    if problems:
        raise _unusable(problems)

    try:
        exists = find_profile(profile.name, ctx.env)
    except ConfigError:
        exists = None  # a broken file of that name: replaced
    if exists is not None and exists.path is None:
        raise CliError(
            f"'{profile.name}' is a built-in profile", USAGE, hint="import it under another name: --name NAME"
        )
    if exists is not None and exists.config == profile.config and exists.label == profile.label:
        ctx.say(
            f"{ctx.style.ok('✓')} You already have {ctx.style.bold(profile.label)} ({profile.name}),"
            " the same."
        )
        return exists
    if exists is not None and not force:
        if not ctx.interactive:
            raise CliError(
                f"you already have a profile named '{profile.name}'",
                USAGE,
                hint="replace it with --force, or keep both with --name NEW-NAME",
            )
        if not _confirm(ctx, f"You already have {exists.label}. Replace it?", False):
            ctx.say(ctx.style.dim("Kept yours. Import it under another name with --name NEW-NAME."))
            return None
    saved = Profile(profile.name, profile.label, profile.summary, profile.config)
    path = profile_files.save(saved, ctx.env)
    ctx.say(f"{ctx.style.ok('✓')} Added {ctx.style.bold(saved.label)} ({saved.name}): {saved.summary}")
    ctx.note(ctx.estyle.dim(f"saved to {path}"))
    return saved


def _unusable(problems: list[str]) -> CliError:
    lines = "".join(f"\n  - {p}" for p in problems)
    return CliError(
        f"this profile cannot be used here:{lines}",
        USAGE,
        hint="fix the file and import it again, or ask for a new share code",
    )


def _read_source(ctx: Ctx, source: str) -> tuple[str, str]:
    from intelligent_model_router import profile_files

    source = source.strip()
    # A code pasted from a chat often comes in quotes or broken over lines; it has no spaces of its own.
    unquoted = source.strip("\"'`‘’“” \t\r\n")
    if unquoted.startswith(profile_files.CODE_PREFIX):
        return "".join(unquoted.split()), "share code"
    if not unquoted:
        raise CliError(
            "nothing to import",
            USAGE,
            hint="give a profile file, a code that starts with imr1., or - to paste it",
        )
    if source == "-":
        text = ctx.inp.read(profile_files.MAX_TEXT + 1)
        pasted = text.strip("\"'`‘’“” \t\r\n")
        if pasted.startswith(profile_files.CODE_PREFIX):
            return "".join(pasted.split()), "share code"
        return text, "stdin"
    path = Path(source).expanduser()
    if not path.is_absolute():
        path = Path(ctx.cwd) / path
    if path.is_dir():  # Windows says "permission denied" for a folder, so ask first
        raise CliError(f"{path} is a folder; give the profile file inside it", USAGE)
    try:
        if path.stat().st_size > profile_files.MAX_TEXT * 4:
            raise CliError(f"{path} is too big to be a profile", USAGE)
        return path.read_text("utf-8"), str(path)
    except IsADirectoryError:
        raise CliError(f"{path} is a folder; give the profile file inside it", USAGE) from None
    except FileNotFoundError:
        raise CliError(
            f"no file {path}, and it is not a share code",
            USAGE,
            hint="give a profile file, a code that starts with imr1., or - to paste it",
        ) from None
    except (OSError, UnicodeDecodeError) as err:
        raise CliError(f"could not read {path}: {err}", USAGE) from None


# ------------------------------------------------------------------------------------- remove


def _named_in(ctx: Ctx, name: str) -> str | None:
    """Which of your settings names this profile (not only the ones that apply in this folder), if any."""
    from intelligent_model_router.config import find_project_config, read_file, user_config_path

    if (ctx.env.get("IMR_PROFILE") or "").strip().lower() == name:
        return "IMR_PROFILE names it"
    places = [
        ("your settings name it", user_config_path(ctx.env)),
        ("this project's settings name it", find_project_config(ctx.cwd)),
    ]
    for where, path in places:
        try:
            if path is not None and read_file(path).get("profile") == name:
                return where
        except Exception:  # noqa: BLE001 - a file that cannot be read names no profile
            continue
    return None


def profile_remove(ctx: Ctx, args: argparse.Namespace) -> int:
    from intelligent_model_router import profile_files
    from intelligent_model_router.config import builtin_profiles

    name = profile_files.slug(args.name)
    if name in builtin_profiles():
        raise CliError(f"'{name}' is a built-in profile; only your own can be removed", USAGE)
    path = profile_files.path_for(name, ctx.env)
    if not path.exists():
        raise CliError(f"you have no profile named '{name}'", USAGE, hint="see yours with: imr profile list")
    if (where := _named_in(ctx, name)) is not None:
        raise CliError(
            f"'{name}' is in use: {where}",
            USAGE,
            hint="switch to another first, e.g.: imr profile use balanced",
        )
    if not args.yes:
        if not ctx.interactive:
            raise CliError(
                "removing a profile asks first, but this is not a terminal", USAGE, hint="add --yes"
            )
        if not _confirm(ctx, f"Remove {name} ({path})?", False):
            return 1
    profile_files.remove(name, ctx.env)
    ctx.say(f"{ctx.style.ok('✓')} Removed {name}.")
    return 0
