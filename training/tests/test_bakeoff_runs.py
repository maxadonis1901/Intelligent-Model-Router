"""labelling.bakeoff.runs: six runs on one sample, under one spend ceiling, nothing sent unless all fits."""

import pytest
from bakeoff_helpers import BOTH, MEDIUM, dataset, exams, issues

from imr_training.labelling.bakeoff import runs
from imr_training.labelling.bakeoff.runs import (
    Arena,
    Unfinished,
    check_affordable,
    estimate,
    fake_signal,
    open_runs,
    read_run,
    run_bakeoff,
    spend_cap,
    unreadable_first_replies,
)
from imr_training.labelling.bakeoff.sample import build_sample, saved_sample
from imr_training.labelling.costs import BudgetExceeded
from imr_training.labelling.judge import FakeJudge, make_judges
from imr_training.labelling.pipeline import LABELS_DIR, Labeller, Ledger, load_prompts, run_folders
from imr_training.labelling.prompt import VERSIONS
from imr_training.labelling.store import read_jsonl
from imr_training.shared import REPO_ROOT

LABELS = ["v3", "v3 again", "v4", "v4 again", "v4r", "v4r again"]
LEVELS = {"L1": 0.1, "L2": 0.3, "L3": 0.5, "L4": 0.7, "L5": 0.9}


def no_sleep(seconds):
    pass


@pytest.fixture
def arena(tmp_path, monkeypatch):
    for name in ("LABEL_BUDGET_USD", "OPENAI_BUDGET_USD", "ANTHROPIC_BUDGET_USD", "BAKEOFF_BUDGET_USD"):
        monkeypatch.delenv(name, raising=False)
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


def test_a_second_run_sends_nothing_more(arena):
    run_bakeoff(arena, BOTH, poll=0, sleep=no_sleep)
    before = Ledger.read(*run_folders(arena.labels)).used()
    batches = sorted(p.name for p in arena.fake.rglob("batch_*.json"))
    run_bakeoff(arena, BOTH, poll=0, sleep=no_sleep)
    assert sorted(p.name for p in arena.fake.rglob("batch_*.json")) == batches
    assert Ledger.read(*run_folders(arena.labels)).used() == before


def test_the_second_asking_is_not_a_copy_of_the_first(arena):
    run_bakeoff(arena, BOTH, poll=0, sleep=no_sleep)
    first = {row["id"]: row for row in read_jsonl(arena.run_folder("v4") / "labels.jsonl")}
    again = read_jsonl(arena.run_folder("v4", again=True) / "labels.jsonl")
    assert any(row["complexity_a"] != first[row["id"]]["complexity_a"] for row in again)
    assert all(abs(row["complexity_a"] - first[row["id"]]["complexity_a"]) <= 16 for row in again)


# ------------------------------------------------------------------ money


def test_the_estimate_covers_every_run_and_judge(arena):
    cost = estimate(open_runs(arena, BOTH), BOTH)
    assert list(cost) == LABELS
    assert all(set(per_judge) == set(BOTH) for per_judge in cost.values())
    assert all(usd > 0 for per_judge in cost.values() for usd in per_judge.values())
    assert cost["v4"]["claude"] > cost["v4 again"]["claude"]  # 208 prompts against 52
    assert cost["v4r"]["claude"] > cost["v3"]["claude"]  # a longer reply costs more


def test_the_bakeoff_has_its_own_ceiling_inside_the_labelling_cap(arena, monkeypatch):
    assert spend_cap(arena) == 25.0
    monkeypatch.setenv("BAKEOFF_BUDGET_USD", "7.5")
    assert spend_cap(arena) == 7.5
    monkeypatch.setenv("LABEL_BUDGET_USD", "3")
    assert spend_cap(arena) == 3.0  # the labelling cap still binds


def test_what_labelling_runs_have_spent_does_not_use_up_the_bakeoff_ceiling(arena, monkeypatch):
    prompts = load_prompts([arena.sample_file])[:40]
    labelling = Labeller(
        arena.labels / "v4", make_judges(BOTH, arena.fake / "elsewhere", "v4"), prompts, cap=80
    )
    labelling.submit(BOTH)
    labelling.collect(BOTH)
    spent = Ledger.read(arena.labels / "v4").used()
    assert spent > 0
    monkeypatch.setenv("BAKEOFF_BUDGET_USD", "5")
    assert spend_cap(arena) == pytest.approx(spent + 5)
    run_bakeoff(arena, BOTH, poll=0, sleep=no_sleep)
    assert spend_cap(arena) == pytest.approx(spent + 5)  # the bake-off's own spend does not move it


def test_a_negative_ceiling_is_refused(arena, monkeypatch):
    monkeypatch.setenv("BAKEOFF_BUDGET_USD", "-1")
    with pytest.raises(ValueError, match="BAKEOFF_BUDGET_USD"):
        spend_cap(arena)


def test_a_bakeoff_that_does_not_fit_sends_nothing_and_leaves_no_run_record(arena, monkeypatch):
    opened = open_runs(arena, BOTH)
    whole = sum(usd for per_judge in estimate(opened, BOTH).values() for usd in per_judge.values())
    one_run = sum(estimate(opened, BOTH)["v3"].values())
    monkeypatch.setenv("BAKEOFF_BUDGET_USD", str(round(whole - 0.01, 4)))
    assert one_run < whole - 0.01  # the first run alone would fit; the six together do not
    with pytest.raises(BudgetExceeded):
        run_bakeoff(arena, BOTH, poll=0, sleep=no_sleep)
    assert run_folders(arena.labels) == []
    assert list(arena.fake.rglob("batch_*.json")) == []
    assert not any((arena.run_folder(v) / "labels.jsonl").exists() for v in VERSIONS)


def test_the_check_passes_when_everything_fits_and_returns_the_estimate(arena):
    opened = open_runs(arena, BOTH)
    assert check_affordable(opened, BOTH) == estimate(opened, BOTH)


def test_one_judges_own_cap_stops_the_bakeoff_too(arena, monkeypatch):
    monkeypatch.setenv("OPENAI_BUDGET_USD", "0.01")
    with pytest.raises(BudgetExceeded, match="OPENAI_BUDGET_USD"):
        run_bakeoff(arena, BOTH, poll=0, sleep=no_sleep)
    assert run_folders(arena.labels) == []


# ------------------------------------------------------------------ what a version's runs left behind


def labeller(tmp_path, prompts, **claude_options):
    judges = {
        "claude": FakeJudge("claude", "fake-a", tmp_path / "server", version="v4", **claude_options),
        "openai": FakeJudge("openai", "fake-b", tmp_path / "server", version="v4"),
    }
    return Labeller(tmp_path / "labels" / "bakeoff-v4", judges, prompts, cap=80)


def test_a_first_reply_that_could_not_be_read_is_counted_even_when_the_retry_worked(tmp_path):
    prompts = dataset(per_cell=1)[:20]
    lab = labeller(tmp_path, prompts, bad_in_batch=[prompts[0].id, prompts[1].id], bad_always=[prompts[2].id])
    lab.submit(BOTH)
    lab.collect(BOTH)
    assert unreadable_first_replies(lab.root) == {}  # none retried yet
    lab.retry(BOTH)
    assert unreadable_first_replies(lab.root) == {"claude": 3}


def test_reading_a_finished_version(arena):
    run_bakeoff(arena, BOTH, poll=0, sleep=no_sleep)
    sample = sample_of(arena)
    found = read_run(arena, "v4", BOTH)
    assert found.version == "v4"
    assert [row["id"] for row in found.rows] == [row["id"] for row in sample]
    assert len(found.again) == sum(row["repeat"] for row in sample)
    assert found.unreadable == {"claude": 0.0, "openai": 0.0}
    both = arena.run_folder("v4"), arena.run_folder("v4", again=True)
    assert found.usd == pytest.approx(Ledger.read(*both).used()) and found.usd > 0


def test_a_version_whose_replies_often_cannot_be_read_shows_it(arena, monkeypatch):
    sample = sample_of(arena)
    bad = [row["id"] for row in sample[:26]]
    real = runs.make_judges

    def flaky_claude(names, fake, version, **options):
        judges = real(names, fake, version, **options)
        if version == "v4r":
            judges["claude"].bad_in_batch = set(bad)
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
    with pytest.raises(Unfinished, match=r"v4 is not finished.*start_labeling"):
        read_run(arena, "v4", BOTH)
    opened = open_runs(arena, BOTH)
    for lab in opened.values():
        lab.build(*BOTH)  # nothing was sent: every row is pending
    with pytest.raises(Unfinished, match=r"v4 is not finished: 208 prompts are still waiting"):
        read_run(arena, "v4", BOTH)
