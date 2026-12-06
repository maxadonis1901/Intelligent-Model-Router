"""labelling.bakeoff.findings, report and the command line: from six finished runs to GO or NO-GO."""

import json

import pytest
from bakeoff_helpers import BOTH, EVERY_LEVEL, dataset, exams, issues

from imr_training.labelling.bakeoff import __main__ as cli
from imr_training.labelling.bakeoff import runs
from imr_training.labelling.bakeoff.findings import Findings, difficulty_checks, measure
from imr_training.labelling.bakeoff.report import NoLock, NoReport, lock_winner, page, read_summary, summary
from imr_training.labelling.bakeoff.report import write as write_report
from imr_training.labelling.bakeoff.rule import LENGTH
from imr_training.labelling.bakeoff.runs import Arena, Unfinished, run_bakeoff
from imr_training.labelling.bakeoff.sample import build_sample, saved_sample
from imr_training.labelling.pipeline import run_folders
from imr_training.labelling.prompt import VERSIONS
from imr_training.labelling.store import read_jsonl, write_json_atomic
from imr_training.shared import REPO_ROOT


def no_sleep(seconds):
    pass


def new_arena(folder) -> Arena:
    arena = Arena.under(folder)
    saved_sample(arena.sample_file, lambda: build_sample(dataset(), exams(), issues(), 1, EVERY_LEVEL))
    return arena


@pytest.fixture(scope="module")
def finished(tmp_path_factory):
    """A whole fake bake-off whose judges follow the real difficulty, run once for this file."""
    arena = new_arena(tmp_path_factory.mktemp("bakeoff"))
    run_bakeoff(arena, BOTH, poll=0, sleep=no_sleep)
    return arena, measure(arena, BOTH)


@pytest.fixture
def guessing(tmp_path, monkeypatch):
    """A fake bake-off whose judges know nothing about the prompts."""
    monkeypatch.setattr(runs, "fake_signal", lambda sample: None)
    arena = new_arena(tmp_path)
    run_bakeoff(arena, BOTH, poll=0, sleep=no_sleep)
    return arena, measure(arena, BOTH)


# ------------------------------------------------------------------ the two difficulty checks


def known(i, part, group, difficulty, text="x"):
    return {"id": f"bo-{i}", "part": part, "group": group, "difficulty": difficulty, "text": text}


def label(i, a, b, status="ok"):
    scores = {"complexity_a": a, "complexity_b": b, "criteria_a": None, "criteria_b": None}
    return {"id": f"bo-{i}", "status": status, **scores}


def test_a_check_compares_every_version_and_prompt_length_inside_each_benchmark():
    sample = [known(i, "embedllm", "mmlu" if i < 4 else "gpqa", i / 10, "x" * (8 - i)) for i in range(8)]
    sample += [known(10 + i, "swebench", "swebench", float(i), "y" * (i + 1)) for i in range(4)]
    sample += [{"id": "bo-99", "part": "ours", "group": "debugging", "difficulty": None, "text": "ours"}]
    right = [label(i, 10 * i, 10 * i) for i in range(8)] + [label(10 + i, 20 * i, 20 * i) for i in range(4)]
    wrong = [label(i, 80 - 10 * i, 80 - 10 * i) for i in range(8)]
    wrong += [label(10 + i, 60 - 20 * i, 60 - 20 * i) for i in range(4)]
    exam, issue = difficulty_checks(sample, {"v4": right, "v3": wrong})
    assert (exam.name, issue.name) == ("exam questions", "GitHub issues")
    assert list(exam.scores) == ["v4", "v3", LENGTH] and set(exam.difficulty) == {"mmlu", "gpqa"}
    assert (exam.size(), issue.size()) == (8, 4)
    assert (exam.value("v4"), exam.value("v3"), exam.value(LENGTH)) == (1.0, -1.0, -1.0)
    assert (issue.value("v4"), issue.value("v3"), issue.value(LENGTH)) == (1.0, -1.0, 1.0)


def test_only_prompts_every_version_labelled_are_compared():
    sample = [known(i, "embedllm", "mmlu", i / 10) for i in range(6)]
    full = [label(i, 10 * i, 10 * i) for i in range(6)]
    holes = [label(i, 10 * i, 10 * i, status="failed" if i == 2 else "ok") for i in range(6) if i != 5]
    (exam,) = difficulty_checks(sample, {"v3": full, "v4": holes})
    assert exam.size() == 4  # prompt 2 failed for v4, prompt 5 was never labelled by it
    assert exam.difficulty["mmlu"] == [0.0, 0.1, 0.3, 0.4]


def test_with_no_version_or_no_shared_prompt_there_is_nothing_to_check():
    sample = [known(i, "embedllm", "mmlu", i / 10) for i in range(3)]
    assert difficulty_checks(sample, {}) == []
    assert difficulty_checks(sample, {"v3": [label(0, 1, 1)], "v4": [label(1, 1, 1)]}) == []


# ------------------------------------------------------------------ the findings


def test_judges_who_follow_real_difficulty_get_a_go(finished):
    _, found = finished
    assert isinstance(found, Findings) and found.fake
    assert found.verdict.go and found.verdict.dropped == {}
    cheapest = min(VERSIONS, key=lambda v: found.readings[v].stats.usd)
    assert found.verdict.winner == cheapest  # the versions agree alike, so cost decides
    assert [check.name for check in found.checks] == ["exam questions", "GitHub issues"]
    clear = {(gap.check, gap.a, gap.b) for gap in found.gaps if gap.clear}
    assert all((check.name, cheapest, LENGTH) in clear for check in found.checks)  # on both checks


def test_what_is_measured_about_each_version(finished):
    arena, found = finished
    sample = read_jsonl(arena.sample_file)
    ours = sum(row["part"] == "ours" for row in sample)
    assert list(found.readings) == list(VERSIONS)
    for version, reading in found.readings.items():
        assert reading.stats.version == version
        assert reading.stats.parse_failures == 0.0 and reading.unlabelled == 0
        assert 0.2 <= reading.stats.top_band <= 0.45
        assert reading.stats.agreement > 0.9 and reading.agreement_all_prompts > 0.9
        assert set(reading.repeatability) == set(BOTH)
        assert all(0.9 < again < 1.0 for again in reading.repeatability.values())  # alike, not copied
        assert len(reading.ours) == ours and reading.stats.usd > 0
    assert found.readings["v3"].stats.ties >= found.readings["v4"].stats.ties  # criteria break ties


def test_judges_who_guess_get_a_no_go(guessing):
    _, found = guessing
    assert not found.verdict.go and found.verdict.winner is None
    assert set(found.verdict.dropped) == set(VERSIONS)
    assert all("agree" in " ".join(why) for why in found.verdict.dropped.values())
    assert found.checks == [] and found.gaps == []  # nothing passed, so nothing is compared


def test_a_version_with_unreadable_replies_is_dropped_and_left_out_of_the_comparison(tmp_path, monkeypatch):
    arena = new_arena(tmp_path)
    bad = {row["id"] for row in read_jsonl(arena.sample_file)[:26]}
    real = runs.make_judges

    def flaky_claude(names, fake, version, **options):
        judges = real(names, fake, version, **options)
        if version == "v4r":
            judges["claude"].bad_first = bad
        return judges

    monkeypatch.setattr(runs, "make_judges", flaky_claude)
    run_bakeoff(arena, BOTH, poll=0, sleep=no_sleep)
    found = measure(arena, BOTH)
    assert list(found.verdict.dropped) == ["v4r"]
    assert "could not be read" in found.verdict.dropped["v4r"][0]
    assert all(list(check.scores) == ["v3", "v4", LENGTH] for check in found.checks)
    assert found.verdict.go and found.verdict.winner in ("v3", "v4")


def test_an_unfinished_bakeoff_cannot_be_measured(tmp_path):
    with pytest.raises(Unfinished):
        measure(new_arena(tmp_path), BOTH)


# ------------------------------------------------------------------ the page and the numbers file


def test_the_page_says_go_or_no_go_before_anything_else(finished, guessing):
    go = page(finished[1]).splitlines()
    assert go[0] == "# Bake-off report"
    assert go[2] == f"**GO: label the dataset with judge prompt {finished[1].verdict.winner}.**"
    no_go = page(guessing[1]).splitlines()
    assert no_go[2] == "**NO-GO: do not start labelling.**"


def test_a_fake_bakeoff_says_so_at_the_top(finished):
    assert "fake judges" in "\n".join(page(finished[1]).splitlines()[:6])


def test_the_page_shows_every_number_the_rule_reads(finished):
    arena, found = finished
    text = page(found)
    for version in VERSIONS:
        assert f"| {version} |" in text
        assert f"${found.readings[version].stats.usd:.2f}" in text
    for needle in ("at most 1%", "at most 45%", "at most 5%", "at least 0.60", "prompt length alone"):
        assert needle in text
    for needle in ("Exam questions", "GitHub issues", "asked twice", "after flattening", "█"):
        assert needle in text
    assert "trivial   0.0-0.2" in text  # the bar charts


def test_status_lists_the_six_runs_and_says_once_what_was_spent(finished, capsys):
    arena, _ = finished
    assert cli.main(["status", "--fake", str(arena.fake)]) == 0
    lines = capsys.readouterr().out.splitlines()
    assert [line.split(":")[0] for line in lines[:6]] == [
        "v3",
        "v3 again",
        "v4",
        "v4 again",
        "v4r",
        "v4r again",
    ]
    assert all("done" in line and "spent" not in line for line in lines[:6])
    assert len(lines) == 7 and lines[6].startswith("spent $") and " of $" not in lines[6]  # no cap


def test_a_gap_that_rounds_to_nothing_is_not_given_a_sign(finished):
    text = page(finished[1])
    assert "+0.00" not in text and "-0.00" not in text
    assert "| 0.00 |" in text  # two versions that score alike


def test_the_examples_come_from_our_own_prompts_only(finished):
    arena, found = finished
    text = page(found)
    assert "## What the winner calls easy and hard" in text
    assert "prompt at L" in text  # our made-up dataset prompts
    borrowed = [row["text"] for row in read_jsonl(arena.sample_file) if row["part"] != "ours"]
    assert borrowed and not any(theirs[:40] in text for theirs in borrowed)  # other people's text stays out


def test_a_no_go_page_names_why_every_version_was_dropped(guessing):
    text = page(guessing[1])
    assert "## What the winner calls easy and hard" not in text
    for version in VERSIONS:
        assert f"- {version}: " in text
    assert "Nothing more is spent" in text


def test_the_numbers_file(finished):
    arena, found = finished
    numbers = summary(found)
    assert json.loads(json.dumps(numbers)) == numbers  # plain JSON
    assert (numbers["fake"], numbers["go"], numbers["winner"]) == (True, True, found.verdict.winner)
    assert set(numbers["versions"]) == set(VERSIONS)
    assert set(numbers["versions"]["v4"]) >= {"parse_failures", "top_band", "ties", "agreement", "usd"}
    assert set(numbers["checks"]) == {"exam questions", "GitHub issues"}
    assert LENGTH in numbers["checks"]["exam questions"]["scorers"]
    assert all({"check", "a", "b", "gap", "low", "high", "clear"} <= set(gap) for gap in numbers["gaps"])


def test_writing_the_report_saves_both_files_and_they_can_be_read_back(finished):
    arena, found = finished
    write_report(arena, found)
    assert arena.report_page.read_text(encoding="utf-8") == page(found) + "\n"
    assert read_summary(arena) == summary(found)


def test_no_report_yet(tmp_path):
    with pytest.raises(NoReport, match="start_bakeoff"):
        read_summary(Arena.under(tmp_path))


# ------------------------------------------------------------------ locking the winner


def real_arena(folder) -> Arena:
    return Arena(folder / "bakeoff", folder / "labels", folder / "BAKEOFF-REPORT.md")


@pytest.fixture
def project_file(tmp_path):
    text = (REPO_ROOT / "project.json").read_text(encoding="utf-8")
    locked = json.loads(text)["labelling"]["prompt_version"]
    if locked is not None:
        text = text.replace(f'"prompt_version": "{locked}"', '"prompt_version": null')
    path = tmp_path / "project.json"
    path.write_text(text, encoding="utf-8")
    return path


def locked_version(path) -> str | None:
    return json.loads(path.read_text(encoding="utf-8"))["labelling"]["prompt_version"]


def test_a_real_go_locks_its_winner(tmp_path, project_file):
    arena = real_arena(tmp_path)
    write_json_atomic(arena.report_file, {"fake": False, "go": True, "winner": "v4"})
    assert lock_winner(arena, project_file) == "v4"
    assert locked_version(project_file) == "v4"


def test_a_no_go_locks_nothing(tmp_path, project_file):
    arena = real_arena(tmp_path)
    write_json_atomic(arena.report_file, {"fake": False, "go": False, "winner": "v4"})
    with pytest.raises(NoLock, match="NO-GO"):
        lock_winner(arena, project_file)
    assert locked_version(project_file) is None


def test_fake_judges_never_choose_the_real_prompt(finished, tmp_path, project_file):
    arena, found = finished
    write_report(arena, found)
    with pytest.raises(NoLock, match="fake"):
        lock_winner(arena, project_file)
    elsewhere = real_arena(tmp_path)  # a fake report copied to where a real one would be
    write_json_atomic(elsewhere.report_file, summary(found))
    with pytest.raises(NoLock, match="fake"):
        lock_winner(elsewhere, project_file)
    assert locked_version(project_file) is None


def test_no_report_no_lock(tmp_path, project_file):
    with pytest.raises(NoReport):
        lock_winner(real_arena(tmp_path), project_file)


# ------------------------------------------------------------------ the command line


def test_the_whole_bakeoff_from_the_command_line(tmp_path, capsys):
    arena = new_arena(tmp_path)
    fake = ["--fake", str(tmp_path)]
    assert cli.main(["sample", *fake]) == 0
    counts = json.loads(capsys.readouterr().out)
    assert counts["prompts"] == len(read_jsonl(arena.sample_file)) and counts["asked_twice"] > 0

    assert "estimate" not in cli.COMMANDS  # nothing is estimated or capped: the run sends everything
    assert run_folders(arena.labels) == []

    assert cli.main(["winner", *fake]) == 10  # no report yet
    capsys.readouterr()
    assert cli.main(["run", "--poll", "0", *fake]) == 0
    out = capsys.readouterr().out
    assert "**GO: label the dataset with judge prompt" in out
    assert arena.report_page.exists() and arena.report_file.exists()

    assert cli.main(["winner", *fake]) == 0
    assert capsys.readouterr().out.strip() == read_summary(arena)["winner"]
    assert cli.main(["report", *fake]) == 0  # rebuilt from what is on disk
    capsys.readouterr()
    assert cli.main(["lock", *fake]) == cli.NO_GO  # fake judges never choose the real prompt
    assert "fake" in capsys.readouterr().err


def test_a_real_run_needs_yes(tmp_path, capsys):
    with pytest.raises(SystemExit) as stop:
        cli.main(["run"])
    assert stop.value.code == 2 and "--yes" in capsys.readouterr().err


def test_a_no_go_from_the_command_line(tmp_path, capsys, monkeypatch):
    monkeypatch.setattr(runs, "fake_signal", lambda sample: None)
    new_arena(tmp_path)
    fake = ["--fake", str(tmp_path)]
    assert cli.main(["run", "--poll", "0", *fake]) == 0  # the bake-off itself worked
    assert "**NO-GO: do not start labelling.**" in capsys.readouterr().out
    assert cli.main(["winner", *fake]) == cli.NO_GO  # its own code: a crash also exits 1
    assert "NO-GO" in capsys.readouterr().err


def test_ctrl_c_in_the_bakeoff_is_a_clean_stop_and_a_rerun_finishes_it(tmp_path, capsys, monkeypatch):
    """Ctrl-C in the second run: no traceback, exit 130, what was asked is kept, and the next run
    asks only the rest."""
    arena = new_arena(tmp_path)
    fake = ["--fake", str(tmp_path)]
    real = runs.label_all
    started = []

    def interrupted(lab, names, poll, **kwargs):
        started.append(lab)
        if len(started) == 2:
            raise KeyboardInterrupt  # the first run is finished and saved, the second not begun
        real(lab, names, poll, **kwargs)

    monkeypatch.setattr(runs, "label_all", interrupted)
    assert cli.main(["run", "--poll", "0", *fake]) == 130
    err = capsys.readouterr().err
    assert "Ctrl-C" in err and "./start_bakeoff.sh" in err and "Traceback" not in err
    first = started[0]
    kept = {name: len(first.replies(name)) for name in BOTH}
    assert all(kept.values()) and not arena.report_file.exists()
    monkeypatch.setattr(runs, "label_all", real)
    assert cli.main(["run", "--poll", "0", *fake]) == 0
    assert {name: len(first.replies(name)) for name in BOTH} == kept  # nothing asked twice
    assert arena.report_file.exists()


def test_an_unfinished_bakeoff_has_no_report(tmp_path, capsys):
    new_arena(tmp_path)
    assert cli.main(["report", "--fake", str(tmp_path)]) == 10
    assert "not finished" in capsys.readouterr().err


def test_start_bakeoff_reads_only_the_no_go_code_as_no_go():
    """A crash or a missing report must stop the script with its message, not read as NO-GO."""
    script = (REPO_ROOT / "start_bakeoff.sh").read_text()
    assert "winner 2>/dev/null" not in script
    assert f"{cli.NO_GO})" in script
    assert cli.NO_GO not in (0, 1, 2, 3, 4, 5, 6, 7, 8, 9, cli.NOT_READY)
