"""Your own profiles: the files, share codes, the editor, the imr profile commands and setup's Custom…"""

from __future__ import annotations

import base64
import io
import json
import zlib
from pathlib import Path

import pytest

from intelligent_model_router import profile_files as pf
from intelligent_model_router.cli import main
from intelligent_model_router.cli import profile_editor as editor
from intelligent_model_router.cli.base import USAGE, Ctx
from intelligent_model_router.cli.output import Style
from intelligent_model_router.config import (
    ConfigError,
    Profile,
    builtin_profiles,
    check,
    defaults,
    find_profile,
    load_config,
    merge,
    profiles,
)

MODELS = ("haiku", "sonnet", "opus", "fable")
NIGHT_OWL = """\
# Intelligent Model Router profile
name: night-owl
label: Night owl
tiers: haiku 50%, sonnet 45%, opus 5%
default: sonnet
unsure: escalate
type security: at least opus
"""


@pytest.fixture
def env(tmp_path, monkeypatch):
    monkeypatch.setenv("IMR_ENGINE", "fake")
    home = tmp_path / "home"
    home.mkdir()
    return {
        "IMR_STATE_HOME": str(tmp_path / "state"),
        "IMR_CONFIG_HOME": str(tmp_path / "config"),
        "CLAUDE_CONFIG_DIR": str(tmp_path / "claude"),
        "HOME": str(home),
        "SHELL": "/bin/zsh",
        "PATH": str(tmp_path / "bin"),
        "NO_COLOR": "1",
    }


@pytest.fixture
def other(tmp_path, env):
    """Another computer: its own settings and state."""
    return {**env, "IMR_STATE_HOME": str(tmp_path / "state2"), "IMR_CONFIG_HOME": str(tmp_path / "config2")}


class Run:
    def __init__(self, code: int, out: str, err: str):
        self.code, self.out, self.err = code, out, err


def imr(env, *argv: str, inp: str = "", keys: list[str] | None = None) -> Run:
    out, err = io.StringIO(), io.StringIO()
    ctx = Ctx(env=env, cwd=Path(env["HOME"]), out=out, err=err, inp=io.StringIO(inp), keys=False)
    if keys is not None:
        pressed = iter(keys)
        ctx.term.key_source = lambda: next(pressed)
    code = main(list(argv), ctx)
    return Run(code, out.getvalue(), err.getvalue())


def saved_profile(env) -> str:
    return json.loads((Path(env["IMR_CONFIG_HOME"]) / "config.json").read_text(encoding="utf-8"))["profile"]


# ---------------------------------------------------------------------------------- the files


@pytest.mark.parametrize("name", list(builtin_profiles()))
def test_every_builtin_profile_reads_back_from_its_text(name):
    p = builtin_profiles()[name]
    mine = Profile("my-" + name, p.label, p.summary, p.config)
    back = pf.parse(pf.to_text(mine))
    assert (back.name, back.label, back.config) == (mine.name, mine.label, mine.config)
    assert pf.parse(pf.encode(mine)).config == mine.config  # and from its share code


def test_a_profile_file_by_hand():
    p = pf.parse(NIGHT_OWL)
    assert (p.name, p.label) == ("night-owl", "Night owl")
    assert [t["model"] for t in p.config["tiers"]] == ["haiku", "sonnet", "opus"]
    assert p.config["types"] == {"security": {"min_model": "opus"}}
    assert p.summary.startswith("haiku 50%")  # no 'about': made from the tiers


def test_type_lines_in_words():
    text = NIGHT_OWL + "type writing_editing: always haiku\ntype debugging: at least sonnet, at most opus\n"
    types = pf.parse(text).config["types"]
    assert types["writing_editing"] == {"model": "haiku"}
    assert types["debugging"] == {"min_model": "sonnet", "max_model": "opus"}


@pytest.mark.parametrize(
    ("change", "says"),
    [
        ("colour: red\n", "'colour' is not a profile setting"),
        ("type nonsense: always haiku\n", "'nonsense' is not a prompt type"),
        ("type security: at least haiku\n", "type security is set twice"),
        ("tiers: haiku 100%\n", "tiers is set twice"),
        ("just words\n", "should be 'key: value'"),
    ],
)
def test_a_broken_line_says_which_and_why(change, says):
    with pytest.raises(ConfigError) as err:
        pf.parse(NIGHT_OWL + change, source="night-owl.txt")
    assert any(says in p and "line 8" in p for p in err.value.problems), err.value.problems


def test_bad_values_are_refused():
    for text, says in [
        (NIGHT_OWL.replace("unsure: escalate", "unsure: maybe"), "unsure"),
        (NIGHT_OWL.replace("name: night-owl", "name: balanced"), "built-in"),
        ("name: x\n", "no tiers"),
    ]:
        with pytest.raises(ConfigError) as err:
            pf.parse(text)
        assert says in " ".join(err.value.problems), err.value.problems


def test_shared_text_cannot_carry_terminal_codes():
    p = pf.parse(NIGHT_OWL.replace("label: Night owl", "label: Night\x1b[2J owl\x07"))
    assert p.label.isprintable() and "\x1b" not in p.label


def test_a_json_profile_sets_only_the_profile_keys():
    doc = {"name": "j", "config": {"tiers": [{"share": 1, "model": "haiku"}]}}
    assert pf.parse(json.dumps(doc)).config["default_model"] == "haiku"
    doc["config"]["proxy"] = {"port": 1}
    with pytest.raises(ConfigError, match="sets only"):
        pf.parse(json.dumps(doc))


def test_a_share_code_cut_short_or_changed_is_refused():
    code = pf.encode(pf.parse(NIGHT_OWL))
    assert code.startswith("imr1.") and "\n" not in code
    for broken in (code[:-6], code[:20] + "!!" + code[22:]):
        with pytest.raises(ConfigError, match="share code"):
            pf.parse(broken)


def test_a_share_code_that_unpacks_huge_is_refused_without_unpacking_it_all():
    bomb = zlib.compress(b"a" * 5_000_000, 9)
    code = "imr1." + base64.urlsafe_b64encode(bomb).decode().rstrip("=")
    with pytest.raises(ConfigError, match="too long"):
        pf.parse(code)


def test_names_from_any_text():
    assert pf.slug("  Night Owl!! ") == "night-owl"
    assert pf.name_problem("night-owl") is None
    assert "built-in" in pf.name_problem("save-money")
    assert pf.name_problem("Night Owl") is not None


# ---------------------------------------------------------------------------------- the folder


def test_your_profile_is_used_like_a_builtin_one(env):
    pf.save(pf.parse(NIGHT_OWL), env)
    assert "night-owl" in profiles(env) and profiles(env)["night-owl"].path
    config = load_config(use_files=False, env=env, flags={"profile": "night-owl"})
    assert [t["model"] for t in config["tiers"]] == ["haiku", "sonnet", "opus"]
    assert config["types"]["security"] == {"min_model": "opus"}


def test_a_missing_profile_says_how_to_bring_it(env):
    with pytest.raises(ConfigError) as err:
        load_config(use_files=False, env=env, flags={"profile": "night-owl"})
    assert "imr profile import" in err.value.problems[0]


def test_a_broken_file_is_listed_apart_and_cannot_be_used(env):
    folder = pf.folder(env)
    folder.mkdir(parents=True)
    (folder / "oops.txt").write_text("tiers: haiku 30%\n", encoding="utf-8")
    mine, broken = pf.mine(env)
    assert "oops" in broken and "oops" not in mine
    with pytest.raises(ConfigError):
        find_profile("oops", env)
    r = imr(env, "profile", "list")
    assert "oops" in r.out and "cannot be used" in r.out


# ---------------------------------------------------------------------------------- the editor


def draft(name: str = "balanced") -> editor.Draft:
    return editor.Draft.start(builtin_profiles()[name], MODELS)


def percents(d: editor.Draft) -> list[int]:
    return [p for _, p in d.tiers]


def test_a_draft_starts_as_its_profile_in_whole_percents():
    d = draft()
    assert d.tiers == [["haiku", 20], ["sonnet", 40], ["opus", 30], ["fable", 10]]
    assert d.config()["tiers"] == builtin_profiles()["balanced"].config["tiers"]


@pytest.mark.parametrize("shares", [[1 / 3, 1 / 3, 1 / 3], [0.004, 0.996], [0.125] * 8])
def test_whole_percents_add_up_and_never_drop_a_tier(shares):
    out = editor.whole_percents([{"share": s, "model": "haiku"} for s in shares])
    assert sum(out) == 100 and min(out) >= 1


def test_the_arrows_move_the_edge_and_keep_every_tier():
    d = draft()
    d.press("right")
    assert percents(d) == [21, 39, 30, 10]
    for _ in range(60):
        d.press("]")
    assert percents(d) == [59, 1, 30, 10] and "at least 1%" in d.note
    d.press("up")  # wraps to the last tier: its left edge moves
    assert d.selected == 3
    d.press("[")
    assert percents(d) == [59, 1, 25, 15]  # the edge moves left, so the last tier grows
    assert sum(percents(d)) == 100


def test_adding_removing_and_changing_tiers():
    d = draft("max-savings")
    n = len(d.tiers)
    d.press("1")
    d.press("+")
    assert len(d.tiers) == n + 1 and d.selected == 1 and sum(percents(d)) == 100
    d.press("m")
    model = d.tiers[1][0]
    d.press("M")
    assert d.tiers[1][0] != model
    d.press("-")
    assert len(d.tiers) == n and sum(percents(d)) == 100
    for _ in range(10):
        d.press("x")
    assert len(d.tiers) == 1 and d.tiers[0][1] == 100 and "at least one tier" in d.note


def test_the_other_settings_and_undo():
    d = draft("best-quality")
    assert d.security == "opus"
    d.press("s")
    assert d.security == "fable"
    d.press("s")
    assert d.security is None and "security" not in d.config()["types"]
    d.press("u")
    d.press("d")
    d.press("right")
    d.press("r")
    assert d.config() == builtin_profiles()["best-quality"].config | {"unsure": {"action": "escalate"}}


def test_presets_and_a_warning_for_a_weaker_model_later():
    d = draft()
    d.press("p")
    assert d.based_on == "Save money"
    d.tiers = [["opus", 50], ["haiku", 50]]
    assert d.warnings() and "weaker" in d.warnings()[0]


def test_every_draft_is_a_valid_profile():
    d = draft()
    for key in "+m+m]]s d u-[[".replace(" ", "") + "+++++++":
        d.press(key)
        cfg = merge(defaults(), d.config())
        assert check(cfg) == [], (key, d.tiers)
        pf.parse(pf.to_text(Profile("x-y", "X", "", d.config())))


def test_enter_saves_and_esc_cancels():
    assert draft().press("enter") == "done"
    assert draft().press("esc") == "cancel"
    assert draft().press("q") == "cancel"


def test_the_bar_is_as_wide_as_asked_with_a_cell_for_each_tier():
    for pcts, size in [([20, 40, 30, 10], 60), ([97, 1, 1, 1], 24), ([1] * 7 + [93], 24)]:
        widths = editor.cells(pcts, size)
        assert sum(widths) == size and min(widths) >= 1


def test_the_screen_shows_the_tiers_cost_and_samples():
    from intelligent_model_router.cli.setup import SAMPLES, stored_sample_scores

    config = load_config(use_files=False, env={})
    preview = editor.Previewer(config.data, stored_sample_scores(config))
    d = draft()
    lines = editor.draw(d, preview(d), Style(False), 80, 40)
    screen = "\n".join(lines)
    assert "Make your own profile" in screen and "starting from Balanced" in screen
    assert "❯ haiku 20%" in screen and "of sending everything to Opus" in screen
    assert "Security prompts" in screen and "Five prompts" in screen
    assert SAMPLES[0][:20] in screen
    assert all(len(line) <= 80 for line in lines)
    short = editor.draw(d, preview(d), Style(False), 80, 18)
    assert "Five prompts" not in "\n".join(short)  # a short window keeps the keys and drops the samples


def test_the_cost_follows_the_tiers():
    preview = editor.Previewer(load_config(use_files=False, env={}).data)
    d = draft()
    d.tiers = [["haiku", 100]]
    cheap = preview(d).cost
    d.tiers = [["opus", 100]]
    assert cheap < 0.5 and preview(d).cost == pytest.approx(1.0)


def test_the_loop_draws_on_the_other_screen_and_puts_yours_back():
    out = io.StringIO()
    keys = iter(["right", "right", "enter"])
    preview = editor.Previewer(load_config(use_files=False, env={}).data)
    done = editor.run(
        draft(), preview, out=out, read_key=lambda: next(keys), style=Style(False), size=lambda: (80, 30)
    )
    assert done is not None and percents(done)[0] == 22
    text = out.getvalue()
    assert text.startswith("\x1b[?1049h") and text.endswith("\x1b[?25h\x1b[?1049l")
    keys = iter(["esc"])
    assert editor.run(draft(), preview, out=out, read_key=lambda: next(keys), style=Style(False)) is None


def test_the_screen_is_put_back_after_ctrl_c_too():
    out = io.StringIO()

    def interrupted() -> str:
        raise KeyboardInterrupt

    preview = editor.Previewer(load_config(use_files=False, env={}).data)
    with pytest.raises(KeyboardInterrupt):
        editor.run(draft(), preview, out=out, read_key=interrupted, style=Style(False), size=lambda: (80, 30))
    assert out.getvalue().endswith("\x1b[?25h\x1b[?1049l")


# ------------------------------------------------------------------------------ the commands


def test_new_in_the_editor_then_named_and_shared(env):
    r = imr(
        env,
        "profile",
        "new",
        "--from",
        "balanced",
        "--use",
        keys=["right"] * 10 + ["enter"],
        inp="Night owl\n",
    )
    assert r.code == 0, r.err
    p = find_profile("night-owl", env)
    assert p.label == "Night owl" and p.config["tiers"][0]["share"] == 0.3
    assert "imr profile import imr1." in r.out
    assert saved_profile(env) == "night-owl"


def test_new_cancelled_saves_nothing(env):
    r = imr(env, "profile", "new", keys=["right", "esc"])
    assert r.code == 1 and "Nothing saved" in r.out
    assert pf.mine(env) == ({}, {})


def test_new_in_lines_without_a_terminal(env):
    r = imr(env, "profile", "new", inp="haiku 70%, opus 30%\n3\n\n\nCheap and strong\n")
    assert r.code == 0, r.err
    p = find_profile("cheap-and-strong", env)
    assert [t["model"] for t in p.config["tiers"]] == ["haiku", "opus"]
    assert p.config["types"]["security"] == {"min_model": "sonnet"}


def test_a_name_taken_by_a_builtin_is_asked_again(env):
    r = imr(env, "profile", "new", keys=["enter"], inp="Balanced\nMine\n")
    assert r.code == 0, r.err
    assert "built-in" in r.out and find_profile("mine", env).path


def test_share_on_one_computer_and_import_on_another(env, other):
    pf.save(pf.parse(NIGHT_OWL), env)
    code = imr(env, "profile", "share", "night-owl", "--code").out.strip()
    assert code.startswith("imr1.")
    r = imr(other, "profile", "import", code, "--use")
    assert r.code == 0, r.err
    assert "Added Night owl" in r.out and saved_profile(other) == "night-owl"
    assert find_profile("night-owl", other).config == find_profile("night-owl", env).config
    assert "the same" in imr(other, "profile", "import", code).out


def test_import_a_file_or_from_stdin(env, other, tmp_path):
    file = tmp_path / "shared.txt"
    file.write_text(NIGHT_OWL, encoding="utf-8")
    assert imr(other, "profile", "import", str(file)).code == 0
    r = imr(env, "profile", "import", "-", "--name", "piped", inp=NIGHT_OWL)
    assert r.code == 0, r.err and find_profile("piped", env)


def test_import_never_replaces_yours_unasked(env):
    pf.save(pf.parse(NIGHT_OWL), env)
    changed = NIGHT_OWL.replace("haiku 50%, sonnet 45%", "haiku 60%, sonnet 35%")
    r = imr(env, "profile", "import", "-", inp=changed)
    assert r.code == USAGE and "--force" in r.err
    assert imr(env, "profile", "import", "-", "--force", inp=changed).code == 0
    assert find_profile("night-owl", env).config["tiers"][0]["share"] == 0.6


def test_import_refuses_a_model_this_computer_does_not_have(env):
    r = imr(env, "profile", "import", "-", inp=NIGHT_OWL.replace("haiku 50%", "gpt 50%"))
    assert r.code != 0 and "gpt" in r.err
    assert pf.mine(env) == ({}, {})


def test_import_refuses_a_bad_code_and_a_missing_file(env):
    r = imr(env, "profile", "import", "imr1.abc")
    assert r.code == USAGE and "share code" in r.err and "config show" not in r.err
    r = imr(env, "profile", "import", "nowhere.txt")
    assert r.code == USAGE and "not a share code" in r.err


def test_import_takes_a_code_as_people_paste_it(env):
    code = pf.encode(pf.parse(NIGHT_OWL))
    for pasted, name in [(f'"{code}"', "a"), (f"  {code[:30]}\n{code[30:]}  ", "b"), (f"`{code}`", "c")]:
        r = imr(env, "profile", "import", pasted, "--name", name)
        assert r.code == 0, r.err
        assert pf.parse(NIGHT_OWL).config == find_profile(name, env).config


def test_import_explains_an_empty_source_a_folder_and_an_empty_name(env, tmp_path):
    r = imr(env, "profile", "import", "   ")
    assert r.code == USAGE and "nothing to import" in r.err
    r = imr(env, "profile", "import", str(tmp_path))
    assert r.code == USAGE and "is a folder" in r.err
    (tmp_path / "p.txt").write_text(NIGHT_OWL, encoding="utf-8")
    r = imr(env, "profile", "import", str(tmp_path / "p.txt"), "--name", "🦉")
    assert r.code == USAGE and "no letters or digits" in r.err
    assert pf.mine(env) == ({}, {})


def test_import_reads_a_file_a_windows_editor_saved(env, tmp_path):
    path = tmp_path / "p.txt"
    path.write_bytes(b"\xef\xbb\xbf" + NIGHT_OWL.replace("\n", "\r\n").encode())
    assert imr(env, "profile", "import", str(path)).code == 0
    assert find_profile("night-owl", env).config == pf.parse(NIGHT_OWL).config


def test_a_name_windows_cannot_use_as_a_file_is_refused(env):
    for name in ("con", "nul", "com1", "lpt9"):
        assert "Windows" in pf.name_problem(name)
    assert pf.name_problem("console") is None
    r = imr(env, "profile", "import", "-", inp=NIGHT_OWL.replace("name: night-owl", "name: aux"))
    assert r.code == USAGE and "Windows" in r.err and "cannot be used" in r.err


def test_list_use_and_remove(env):
    pf.save(pf.parse(NIGHT_OWL), env)
    r = imr(env, "profile", "list")
    assert "Yours" in r.out and "Night owl" in r.out and "night-owl.txt" in r.out
    assert imr(env, "profile", "use", "Night owl").code == 0
    assert saved_profile(env) == "night-owl"
    r = imr(env, "profile", "remove", "night-owl", "--yes")
    assert r.code == USAGE and "in use" in r.err
    imr(env, "profile", "use", "balanced")
    assert imr(env, "profile", "remove", "night-owl", "--yes").code == 0
    assert "night-owl" not in profiles(env)
    assert "built-in" in imr(env, "profile", "remove", "balanced", "--yes").err


def test_edit_a_builtin_makes_a_copy(env):
    r = imr(env, "profile", "edit", "save-money", keys=["right", "enter"], inp="Save more\n")
    assert r.code == 0, r.err
    assert find_profile("save-more", env).path
    assert find_profile("save-money", env).config == builtin_profiles()["save-money"].config


def test_edit_your_own_keeps_its_name(env):
    pf.save(pf.parse(NIGHT_OWL), env)
    r = imr(env, "profile", "edit", "night-owl", keys=["right", "enter"], inp="\n")
    assert r.code == 0, r.err
    assert find_profile("night-owl", env).config["tiers"][0]["share"] == 0.51


def test_setup_custom_in_lines(env):
    # profile 5 (Custom…): tiers, security floor 3 (at least sonnet), unsure and default kept, the name;
    # then mode 1 (proxy), no status line, only `imr claude`. The first answer keeps IMR-MODEL as the scorer.
    answers = "1\n5\nhaiku 60%, opus 40%\n3\n\n\nNight owl\n1\nn\n1\n"
    r = imr(env, "setup", "--no-download", inp=answers)
    assert r.code == 0, r.err + r.out
    assert saved_profile(env) == "night-owl"
    assert "Custom…" in r.out and "Import a shared profile…" in r.out
    assert "A test on five prompts" in r.out


def test_setup_imports_a_shared_profile(env, other):
    pf.save(pf.parse(NIGHT_OWL), env)
    code = pf.encode(find_profile("night-owl", env))
    r = imr(other, "setup", "--no-download", inp=f"1\n6\n{code}\n1\nn\n1\n")
    assert r.code == 0, r.err + r.out
    assert saved_profile(other) == "night-owl"


def test_setup_offers_your_profiles_and_takes_them_by_flag(env):
    pf.save(pf.parse(NIGHT_OWL), env)
    r = imr(env, "setup", "--yes", "--profile", "night-owl", "--no-download")
    assert r.code == 0, r.err
    assert saved_profile(env) == "night-owl"


# ---------------------------------------------------------------------------------- found in the last check


@pytest.mark.parametrize(
    "text",
    [
        '{"config": {"tiers": "haiku"}}',
        '{"config": {"tiers": [1, 2]}}',
        '{"config": {"tiers": [{"model": "haiku"}]}}',
        '{"config": {"tiers": [{"model": "haiku", "share": 1}], "types": {"security": "opus"}}}',
        "tiers: haiku 100%\ntype security: opus\n",
    ],
)
def test_a_badly_shaped_profile_is_refused_not_a_crash(text):
    with pytest.raises(ConfigError):
        pf.parse(text, name="odd")


def test_shares_that_are_not_whole_percents_read_back_exactly():
    third = 1 / 3
    tiers = [{"model": m, "share": third} for m in ("haiku", "sonnet", "opus")]
    p = pf.parse(json.dumps({"config": {"tiers": tiers}}), name="thirds")
    back = pf.parse(pf.to_text(p), name="thirds")
    shares = [t["share"] for t in back.config["tiers"]]
    assert shares == pytest.approx([third] * 3, abs=1e-4) and sum(shares) == pytest.approx(1, abs=1e-9)
    assert check(back.config) == []
    assert back.config["default_model"] == "sonnet"


def test_one_file_that_breaks_the_reader_does_not_hide_the_others(env, monkeypatch):
    pf.save(pf.parse(NIGHT_OWL), env)
    pf.folder(env).joinpath("odd.txt").write_text("tiers: haiku 100%\n", encoding="utf-8")
    real = pf.parse

    def parse(text, *, name=None, source="profile"):
        if name == "odd":
            raise RuntimeError("surprise")
        return real(text, name=name, source=source)

    monkeypatch.setattr(pf, "parse", parse)
    found, broken = pf.mine(env)
    assert "night-owl" in found and "RuntimeError" in broken["odd"][0]


def test_new_edit_and_import_work_while_the_profile_in_use_is_gone(env):
    pf.save(pf.parse(NIGHT_OWL), env)
    imr(env, "profile", "use", "night-owl")
    pf.remove("night-owl", env)  # deleted by hand
    r = imr(env, "profile", "new", inp="haiku 70%, opus 30%\n3\n\n\nMine\n")
    assert r.code == 0, r.err
    r = imr(env, "profile", "edit", "balanced", keys=["right", "enter"], inp="Balanced copy\n")
    assert r.code == 0, r.err
    code = pf.encode(pf.parse(NIGHT_OWL))
    assert imr(env, "profile", "import", code).code == 0


def test_edit_keeps_the_file_when_the_label_changes(env):
    pf.save(pf.parse(NIGHT_OWL), env)
    r = imr(env, "profile", "edit", "night-owl", keys=["right", "enter"], inp="Day owl\n")
    assert r.code == 0, r.err
    assert find_profile("night-owl", env).label == "Day owl"
    assert "day-owl" not in profiles(env)


def test_remove_is_refused_while_any_of_your_settings_names_it(env, tmp_path):
    pf.save(pf.parse(NIGHT_OWL), env)
    r = imr({**env, "IMR_PROFILE": "night-owl"}, "profile", "remove", "night-owl", "--yes")
    assert r.code == USAGE and "IMR_PROFILE" in r.err
    project = Path(env["HOME"]) / ".intelligent-model-router.json"
    project.write_text('{"profile": "night-owl"}', encoding="utf-8")
    r = imr(env, "profile", "remove", "night-owl", "--yes")
    assert r.code == USAGE and "this project" in r.err
    project.unlink()
    assert imr(env, "profile", "remove", "night-owl", "--yes").code == 0


def test_tiers_typed_in_lines_must_add_up(env):
    r = imr(env, "profile", "new", inp="haiku 60%, opus 30%\nhaiku 70%, opus 30%\n3\n\n\nMine\n")
    assert r.code == 0, r.err
    assert "add up to 90%" in r.out + r.err
    assert [t["model"] for t in find_profile("mine", env).config["tiers"]] == ["haiku", "opus"]


def test_a_code_piped_in_quotes_is_imported(env):
    code = pf.encode(pf.parse(NIGHT_OWL))
    r = imr(env, "profile", "import", "-", inp=f'"{code}"\n')
    assert r.code == 0, r.err and find_profile("night-owl", env).path


def test_the_security_key_works_when_the_floor_is_a_model_no_longer_listed():
    p = pf.parse(NIGHT_OWL.replace("at least opus", "at least fable"))
    draft = editor.Draft.start(p, ("haiku", "sonnet", "opus"))
    draft.cycle_security()
    assert draft.security in (None, "haiku", "sonnet", "opus")
