"""labelling.bakeoff.runs: six runs on one sample, everything sent, with no spend cap."""

import pytest
from bakeoff_helpers import BOTH, MEDIUM, dataset, exams, issues

from imr_training.labelling.bakeoff import runs
from imr_training.labelling.bakeoff.runs import (
    Arena,
    Unfinished,
    fake_signal,
    open_runs,
    read_run,
    run_bakeoff,
    unreadable_first_replies,
)
from imr_training.labelling.bakeoff.sample import build_sample, saved_sample
from imr_training.labelling.judge import FakeJudge
from imr_training.labelling.pipeline import LABELS_DIR, Labeller, run_folders, spent_usd
from imr_training.labelling.prompt import VERSIONS
from imr_training.labelling.run import label_all
from imr_training.labelling.store import read_jsonl
from imr_training.shared import REPO_ROOT

LABELS = ["v3", "v3 again", "v4", "v4 again", "v4r", "v4r again"]
LEVELS = {"L1": 0.1, "L2": 0.3, "L3": 0.5, "L4": 0.7, "L5": 0.9}


def no_sleep(seconds):
    pass


@pytest.fixture
def arena(tmp_path):
    arena = Arena.under(tmp_path)
    saved_sample(arena.sample_file, lambda: build_sample(dataset(), exams(), issues(), 1, MEDIUM))
    return arena


def sample_of(arena):
    return read_jsonl(arena.sample_file)


# ------------------------------------------------------------------ where things live


def test_the_real_bakeoff_shares_the_labelling_folder_and_so_its_spend_cap():
    real = Arena.real()
    assert real.home == REPO_ROOT / "artifacts" / "bakeoff"
    assert real.labels == LABELS_DIR and real.fake is None
    assert real.run_folder("v4") == LABELS_DIR / "bakeoff-v4"
    assert real.run_folder("v4", again=True) == LABELS_DIR / "bakeoff-v4-again"
    assert real.report_page == REPO_ROOT / "docs" / "BAKEOFF-REPORT.md"


def test_a_fake_bakeoff_keeps_every_file_in_its_own_folder(tmp_path):
    fake = Arena.under(tmp_path)
    paths = [fake.home, fake.labels, fake.sample_file, fake.report_file, fake.report_page]
    paths += [fake.run_folder(v, again=again) for v in VERSIONS for again in (False, True)]
    assert all(tmp_path in path.parents for path in paths)
    assert fake.fake == tmp_path


# ------------------------------------------------------------------ the runs


def test_every_version_gets_the_whole_sample_and_the_repeats_once_more(arena):
    opened = open_runs(arena, BOTH)
    sample = sample_of(arena)
    repeats = [row["id"] for row in sample if row["repeat"]]
    assert list(opened) == LABELS
    for version in VERSIONS:
        first, again = opened[version], opened[f"{version} again"]
        assert (first.version, again.version) == (version, version)
        assert first.order == [row["id"] for row in sample]
        assert again.order == repeats
        assert (first.root, again.root) == (arena.run_folder(version), arena.run_folder(version, again=True))


def test_a_fake_judge_scores_follow_what_is_known_about_each_prompt(arena):
    sample = sample_of(arena)
    signal = fake_signal(sample)
    assert set(signal) == {row["id"] for row in sample}
    assert all(0.0 <= level <= 1.0 for level in signal.values())
    exam = next(row for row in sample if row["part"] == "embedllm")
    assert signal[exam["id"]] == exam["difficulty"]
    hardest = next(row for row in sample if row["part"] == "swebench" and row["difficulty"] == 3.0)
    assert signal[hardest["id"]] == 1.0
    ours = [row for row in sample if row["part"] == "ours"]
    assert all(signal[row["id"]] == LEVELS[row["level_hint"]] for row in ours)


def test_our_own_prompts_follow_the_level_they_were_written_at():
    written = [{"id": level, "part": "ours", "level_hint": level} for level in LEVELS]
    assert fake_signal(written) == LEVELS
    assert fake_signal([{"id": "x", "part": "ours", "level_hint": ""}]) == {"x": 0.5}  # no level known


def test_the_bakeoff_labels_everything_and_builds_every_labels_file(arena):
    opened = run_bakeoff(arena, BOTH, poll=0, sleep=no_sleep)
    sample = sample_of(arena)
    assert list(opened) == LABELS
    for version in VERSIONS:
        rows = read_jsonl(arena.run_folder(version) / "labels.jsonl")
        again = read_jsonl(arena.run_folder(version, again=True) / "labels.jsonl")
        assert [row["id"] for row in rows] == [row["id"] for row in sample]
        assert len(again) == sum(row["repeat"] for row in sample)
        assert {row["status"] for row in rows + again} == {"ok"}
        assert {row["prompt_version"] for row in rows + again} == {version}


def replies_saved(arena):
    return {p: len(read_jsonl(p)) for p in sorted(arena.labels.rglob("replies/*.jsonl"))}


def test_a_second_run_sends_nothing_more(arena):
    run_bakeoff(arena, BOTH, poll=0, sleep=no_sleep)
    before, saved = spent_usd(*run_folders(arena.labels)), replies_saved(arena)
    assert len(saved) == 2 * 2 * len(VERSIONS)  # two judges, each version asked twice
    run_bakeoff(arena, BOTH, poll=0, sleep=no_sleep)
    assert replies_saved(arena) == saved
    assert spent_usd(*run_folders(arena.labels)) == before


def test_the_second_asking_is_not_a_copy_of_the_first(arena):
    run_bakeoff(arena, BOTH, poll=0, sleep=no_sleep)
    first = {row["id"]: row for row in read_jsonl(arena.run_folder("v4") / "labels.jsonl")}
    again = read_jsonl(arena.run_folder("v4", again=True) / "labels.jsonl")
    assert any(row["complexity_a"] != first[row["id"]]["complexity_a"] for row in again)
    assert all(abs(row["complexity_a"] - first[row["id"]]["complexity_a"]) <= 16 for row in again)


# ------------------------------------------------------------------ money: no cap


def test_old_spend_cap_settings_stop_nothing(arena, monkeypatch):
    """The owner pays for the whole run: caps left over in .env are ignored, however low."""
    for name in ("LABEL_BUDGET_USD", "OPENAI_BUDGET_USD", "ANTHROPIC_BUDGET_USD", "BAKEOFF_BUDGET_USD"):
        monkeypatch.setenv(name, "0.01")
    run_bakeoff(arena, BOTH, poll=0, sleep=no_sleep)
    for version in VERSIONS:
        rows = read_jsonl(arena.run_folder(version) / "labels.jsonl")
        assert {row["status"] for row in rows} == {"ok"}
    assert sum(spent_usd(*run_folders(arena.labels)).values()) > 0.01


def test_nothing_is_estimated_or_capped_any_more():
    for gone in ("estimate", "check_affordable", "spend_cap"):
        assert not hasattr(runs, gone), gone


# ------------------------------------------------------------------ what a version's runs left behind


def labeller(tmp_path, prompts, **claude_options):
    judges = {
        "claude": FakeJudge("claude", "fake-a", version="v4", **claude_options),
        "openai": FakeJudge("openai", "fake-b", version="v4"),
    }
    return Labeller(tmp_path / "labels" / "bakeoff-v4", judges, prompts)


def test_a_first_reply_that_could_not_be_read_is_counted_even_when_the_retry_worked(tmp_path):
    prompts = dataset(per_cell=1)[:20]
    lab = labeller(tmp_path, prompts, bad_first=[prompts[0].id, prompts[1].id], bad_always=[prompts[2].id])
    assert unreadable_first_replies(lab.root) == {}  # nothing asked yet
    label_all(lab, BOTH, poll=0)
    assert unreadable_first_replies(lab.root) == {"claude": 3, "openai": 0}
    assert lab.status()["judges"]["claude"]["valid"] == 19  # two retries worked, one did not


def test_reading_a_finished_version(arena):
    run_bakeoff(arena, BOTH, poll=0, sleep=no_sleep)
    sample = sample_of(arena)
    found = read_run(arena, "v4", BOTH)
    assert found.version == "v4"
    assert [row["id"] for row in found.rows] == [row["id"] for row in sample]
    assert len(found.again) == sum(row["repeat"] for row in sample)
    assert found.unreadable == {"claude": 0.0, "openai": 0.0}
    both = arena.run_folder("v4"), arena.run_folder("v4", again=True)
    assert found.usd == pytest.approx(sum(spent_usd(*both).values())) and found.usd > 0


def test_a_version_whose_replies_often_cannot_be_read_shows_it(arena, monkeypatch):
    sample = sample_of(arena)
    bad = [row["id"] for row in sample[:26]]
    real = runs.make_judges

    def flaky_claude(names, fake, version, **options):
        judges = real(names, fake, version, **options)
        if version == "v4r":
            judges["claude"].bad_first = set(bad)
        return judges

    monkeypatch.setattr(runs, "make_judges", flaky_claude)
    run_bakeoff(arena, BOTH, poll=0, sleep=no_sleep)
    repeats = sum(row["repeat"] for row in sample)
    again_bad = sum(row["repeat"] for row in sample[:26])
    found = read_run(arena, "v4r", BOTH)
    assert found.unreadable["claude"] == pytest.approx((26 + again_bad) / (len(sample) + repeats))
    assert found.unreadable["openai"] == 0.0
    assert read_run(arena, "v4", BOTH).unreadable == {"claude": 0.0, "openai": 0.0}


def test_an_unfinished_version_cannot_be_read(arena):
    with pytest.raises(Unfinished, match=r"v4 is not finished.*start_bakeoff"):
        read_run(arena, "v4", BOTH)
    opened = open_runs(arena, BOTH)
    for lab in opened.values():
        lab.build(*BOTH)  # nothing was sent: every row is pending
    with pytest.raises(Unfinished, match=r"v4 is not finished: 208 prompts are still waiting"):
        read_run(arena, "v4", BOTH)
