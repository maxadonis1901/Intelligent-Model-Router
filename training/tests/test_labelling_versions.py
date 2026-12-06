"""Judge prompt versions end to end: each judge sends its version's prompt, replies are parsed in that
version's format, and a run folder belongs to one version for good."""

import json

import pytest

from imr_training.labelling import prompt as prompt_module
from imr_training.labelling.__main__ import main
from imr_training.labelling.anthropic_judge import AnthropicJudge
from imr_training.labelling.costs import BudgetExceeded
from imr_training.labelling.judge import FakeJudge, fake_label
from imr_training.labelling.openai_judge import OpenAIJudge
from imr_training.labelling.parse import parse_label
from imr_training.labelling.pipeline import (
    LABELS_DIR,
    Labeller,
    Ledger,
    Prompt,
    VersionMismatch,
    load_prompts,
    run_folders,
)
from imr_training.labelling.prompt import (
    VERSIONS,
    NoVersionChosen,
    default_version,
    reply_limit,
    system_prompt,
)
from imr_training.labelling.smoke import pick_smoke, run_smoke, smoke_report
from imr_training.shared import type_names

TYPES = type_names()
BOTH = ["claude", "openai"]


def prompts(n=12):
    return [Prompt(f"imr-{i:04d}", f"prompt number {i} " * 3, TYPES[i % 23], "train") for i in range(n)]


def make(tmp_path, version, n=12, root="labels", **fake):
    judges = {
        name: FakeJudge(name, model, tmp_path / "server" / version, version=version, **fake.get(name, {}))
        for name, model in (("claude", "fake-a"), ("openai", "fake-b"))
    }
    return Labeller(tmp_path / root, judges, prompts(n), cap=80.0, batch_size=6, workers=2)


def lock(monkeypatch, version):
    """Pretend project.json names this version (None: nothing locked yet)."""
    labelling = {"prompt_version": version} if version else {}
    monkeypatch.setattr(prompt_module, "project", lambda: {"labelling": labelling})


# ------------------------------------------------------------------ which version


def test_no_version_until_one_is_locked(monkeypatch):
    lock(monkeypatch, None)
    with pytest.raises(NoVersionChosen) as e:
        default_version()
    assert "start_labeling.sh" in str(e.value)
    lock(monkeypatch, "v4")
    assert default_version() == "v4"
    lock(monkeypatch, "v9")
    with pytest.raises(ValueError):
        default_version()


def test_real_judges_take_the_locked_version_or_the_one_given(monkeypatch):
    lock(monkeypatch, None)
    for cls in (AnthropicJudge, OpenAIJudge):
        with pytest.raises(NoVersionChosen):
            cls(client=object())
        assert cls(client=object(), version="v4r").version == "v4r"
        with pytest.raises(ValueError):
            cls(client=object(), version="v9")
    lock(monkeypatch, "v4")
    assert AnthropicJudge(client=object()).version == "v4"
    assert OpenAIJudge(client=object()).version == "v4"


@pytest.mark.parametrize("version", VERSIONS)
def test_each_judge_sends_its_versions_prompt(version):
    p = AnthropicJudge(client=object(), version=version).params("hello")
    assert p["system"][0]["text"] == system_prompt(version)
    # a cut-off reply is billed and lost, so Claude's limit grows with the reply format
    assert p["max_tokens"] == reply_limit(version)
    b = OpenAIJudge(client=object(), version=version).body("hello")
    assert b["input"][0]["content"][0]["text"] == system_prompt(version)
    assert b["max_output_tokens"] == 1024  # hidden reasoning counts against it, whatever the format


@pytest.mark.parametrize("version", VERSIONS)
def test_fake_judge_replies_in_the_versions_format(version, tmp_path):
    seen = set()
    for name in BOTH:
        for i in range(40):
            raw = fake_label(name, f"imr-{i}", version)
            label = parse_label(raw, version)
            seen.add(raw)
            assert (label.criteria is None) == (version == "v3")
            assert (label.reason is None) == (version != "v4r")
            # the same judge gives a prompt the same type and overall score in every version
            v3 = parse_label(fake_label(name, f"imr-{i}", "v3"), "v3")
            assert (label.type, label.overall) == (v3.type, v3.overall)
    assert len(seen) > 70
    judge = FakeJudge("claude", "fake-a", tmp_path, version=version)
    assert judge.version == version and judge.output_limit == reply_limit(version)
    assert judge.label_one("imr-1", "x").text == fake_label("claude", "imr-1", version)


# ------------------------------------------------------------------ a run folder has one version


@pytest.mark.parametrize("version", VERSIONS)
def test_full_run_keeps_criteria_and_reasons(version, tmp_path):
    lab = make(tmp_path, version, claude={"bad_in_batch": {"imr-0003"}}, openai={"bad_always": {"imr-0007"}})
    assert lab.version == version
    lab.submit(BOTH)
    lab.collect()
    assert lab.retry(BOTH) == {"valid": 1, "failed": 1}
    assert lab.build("claude", "openai") == {"ok": 11, "failed": 1}
    rows = {json.loads(x)["id"]: json.loads(x) for x in (tmp_path / "labels" / "labels.jsonl").open()}
    assert {r["prompt_version"] for r in rows.values()} == {version}
    for pid, r in rows.items():
        a = parse_label(fake_label("claude", pid, version), version)
        assert (r["type_a"], r["complexity_a"]) == (a.type, a.overall)
        assert r["criteria_a"] == (list(a.criteria) if a.criteria else None)
        assert r["reason_a"] == a.reason
        if r["status"] == "ok":
            b = parse_label(fake_label("openai", pid, version), version)
            assert r["criteria_b"] == (list(b.criteria) if b.criteria else None)
            assert r["raw_complexity"] == pytest.approx((a.overall + b.overall) / 200)
    # the failed row keeps the answer of the judge that did reply
    assert rows["imr-0007"]["status"] == "failed" and rows["imr-0007"]["complexity_b"] is None


def test_run_record_names_the_version_and_another_is_refused(tmp_path):
    lab = make(tmp_path, "v4")
    assert not lab.manifest_path.exists()  # looking at a new folder writes nothing
    lab.status()
    assert not lab.manifest_path.exists()
    lab.submit(BOTH)
    m = json.loads(lab.manifest_path.read_text())
    assert m["prompt_version"] == "v4" and m["batches"]
    assert {b["prompt_version"] for b in m["batches"]} == {"v4"}
    for other in ("v3", "v4r"):
        with pytest.raises(VersionMismatch) as e:
            make(tmp_path, other)
        assert "v4" in str(e.value) and other in str(e.value)
    assert make(tmp_path, "v4").status()["judges"]["claude"]["in_flight"] == 12  # the same version resumes


def test_smoke_test_claims_the_folder_too(tmp_path):
    """The smoke test runs before any batch, and its replies must not be read under another prompt."""
    lab = make(tmp_path, "v4r")
    assert run_smoke(lab, BOTH, 6, seed=1) == {"claude": 6, "openai": 6}
    assert json.loads(lab.manifest_path.read_text())["prompt_version"] == "v4r"
    row = json.loads(lab.smoke_file("claude").read_text().splitlines()[0])
    assert row["prompt_version"] == "v4r"
    report = smoke_report(lab, "claude", "openai", 6, seed=1, full_estimate=False)
    assert report["prompt_version"] == "v4r" and report["both_valid"] == 6
    example = report["examples"][0]
    assert parse_label(example["claude"], "v4").criteria is not None  # the label line, criteria included
    assert example["reasons"]["claude"].startswith("Fake reason")
    with pytest.raises(VersionMismatch):
        make(tmp_path, "v4")


def test_token_counts_of_one_version_are_never_reused_for_another(tmp_path):
    """An estimate alone leaves no run record (a refused run must leave nothing), so the cached counts
    carry their own prompt: another version counts again."""
    lab = make(tmp_path, "v3")
    lab.token_counts("claude", ["imr-0001", "imr-0002"])
    lab.prefix_tokens("openai")
    assert not lab.manifest_path.exists()
    other = make(tmp_path, "v4")
    calls = []
    for name in BOTH:
        count = other.judges[name].count_tokens
        other.judges[name].count_tokens = lambda text, count=count: calls.append(text) or count(text)
    other.judges["openai"].caches_prefix = True
    other.token_counts("claude", ["imr-0001", "imr-0002"])
    other.prefix_tokens("openai")
    assert len(calls) == 3
    again = make(tmp_path, "v3")  # the first version's counts are still there
    again.judges["claude"].count_tokens = lambda text: pytest.fail("counted twice")
    again.token_counts("claude", ["imr-0001", "imr-0002"])


def test_a_run_record_from_before_versions_is_v3(tmp_path):
    root = tmp_path / "labels"
    root.mkdir()
    (root / "manifest.json").write_text(json.dumps({"version": 1, "batches": []}))
    assert make(tmp_path, "v3").version == "v3"
    with pytest.raises(VersionMismatch):
        make(tmp_path, "v4")


def test_two_judges_must_share_a_version(tmp_path):
    judges = {
        "claude": FakeJudge("claude", "fake-a", tmp_path / "s", version="v4"),
        "openai": FakeJudge("openai", "fake-b", tmp_path / "s", version="v3"),
    }
    with pytest.raises(VersionMismatch):
        Labeller(tmp_path / "labels", judges, prompts(), cap=80.0)


# ------------------------------------------------------------------ command line


def _prompt_file(tmp_path):
    f = tmp_path / "q.jsonl"
    rows = [{"id": p.id, "text": p.text, "type_hint": p.type_hint, "split": "train"} for p in prompts(6)]
    f.write_text("".join(json.dumps(r) + "\n" for r in rows))
    return f


def test_cli_keeps_each_version_in_its_own_folder(tmp_path, monkeypatch, capsys):
    lock(monkeypatch, None)
    assert main(["root", "--prompt-version", "v4"]) == 0
    assert capsys.readouterr().out.strip() == str(LABELS_DIR / "v4")
    lock(monkeypatch, "v4r")
    assert main(["root"]) == 0
    assert capsys.readouterr().out.strip() == str(LABELS_DIR / "v4r")
    assert main(["root", "--root", str(tmp_path / "elsewhere")]) == 0
    assert capsys.readouterr().out.strip() == str(tmp_path / "elsewhere")


def test_cli_refuses_to_label_before_a_version_is_locked(tmp_path, monkeypatch, capsys):
    lock(monkeypatch, None)
    args = ["--fake", str(tmp_path / "server"), "--root", str(tmp_path / "l"), "--prompts"]
    args.append(str(_prompt_file(tmp_path)))
    assert main(["submit", *args]) == 8
    err = capsys.readouterr().err
    assert "start_labeling.sh" in err and not (tmp_path / "l").exists()
    assert main(["submit", "--prompt-version", "v4", *args]) == 0
    assert json.loads((tmp_path / "l" / "manifest.json").read_text())["prompt_version"] == "v4"
    capsys.readouterr()
    # the same folder under another version: refused, nothing sent
    assert main(["submit", "--prompt-version", "v3", *args]) == 9
    assert "v4" in capsys.readouterr().err


# ------------------------------------------------------------------ pools


def test_prompts_carry_their_pool_into_the_labels(tmp_path):
    rows = [
        {"id": "a", "text": "x", "type_hint": TYPES[0], "split": "train", "level_hint": "L2", "pool": "grid"},
        {"id": "b", "text": "y", "type_hint": "conversation", "split": "test", "pool": "short_ask"},
        # files written before pools existed
        {"id": "c", "text": "z", "type_hint": "conversation", "split": "train", "followup": True},
        {"id": "d", "text": "w", "type_hint": TYPES[1], "split": "train"},
    ]
    f = tmp_path / "q.jsonl"
    f.write_text("".join(json.dumps(r) + "\n" for r in rows))
    loaded = load_prompts([f])
    assert [p.pool for p in loaded] == ["grid", "short_ask", "followup", "grid"]
    judges = {
        name: FakeJudge(name, model, tmp_path / "s", version="v4")
        for name, model in (("claude", "fake-a"), ("openai", "fake-b"))
    }
    lab = Labeller(tmp_path / "labels", judges, loaded, cap=80.0)
    lab.submit(BOTH)
    lab.collect()
    lab.build("claude", "openai")
    labels = {json.loads(x)["id"]: json.loads(x) for x in (tmp_path / "labels" / "labels.jsonl").open()}
    assert {i: r["pool"] for i, r in labels.items()} == {
        "a": "grid",
        "b": "short_ask",
        "c": "followup",
        "d": "grid",
    }


def test_smoke_sample_keeps_to_the_grid(tmp_path):
    """One prompt per type and level; a pool's hints are placeholders and would crowd one cell."""
    grid = [Prompt(f"g{i}", "x", TYPES[i % 23], "train", f"L{1 + i % 5}") for i in range(230)]
    asks = [Prompt(f"s{i}", "x", "conversation", "train", "L1", "short_ask") for i in range(50)]
    chosen = pick_smoke(grid + asks, 115, seed=1)
    assert len(chosen) == 115 and {p.pool for p in chosen} == {"grid"}
    assert len(pick_smoke(asks, 10, seed=1)) == 10  # nothing but a pool: still a sample


# ------------------------------------------------------------------ one budget for every version's folder


def beside(tmp_path, version, cap, parent="labels", judge_caps=None):
    """A run of `version` in <parent>/<version>, as the CLI lays run folders out."""
    judges = {
        name: FakeJudge(name, model, tmp_path / "server" / parent / version, version=version)
        for name, model in (("claude", "fake-a"), ("openai", "fake-b"))
    }
    root = tmp_path / parent / version
    return Labeller(root, judges, prompts(), cap=cap, judge_caps=judge_caps, batch_size=6, workers=2)


def full_run_usd(lab):
    return sum(lab.estimate_usd(name, lab.order, batch=True) for name in BOTH)


def test_run_folders_side_by_side_spend_from_one_cap(tmp_path):
    """Each prompt version has its own folder; three versions must not each spend up to the cap."""
    first = beside(tmp_path, "v3", cap=80.0)
    first.submit(BOTH)
    first.collect(BOTH)
    paid = Ledger.read(first.root).used()
    assert paid > 0

    second = beside(tmp_path, "v4", cap=80.0)
    second.cap = full_run_usd(second) * 1.2  # room for this run alone, not for it and the first
    assert second.spent_total() == pytest.approx(paid)  # the cap's figures cover both folders
    with pytest.raises(BudgetExceeded):
        second.submit(BOTH)
    assert not second.manifest_path.exists()  # refused before anything was sent or recorded

    alone = beside(tmp_path, "v4", cap=second.cap, parent="another-budget")
    assert len(alone.submit(BOTH)) == 4


def test_batches_still_running_in_another_folder_count_too(tmp_path):
    first = beside(tmp_path, "v3", cap=80.0)
    first.submit(BOTH)  # nothing collected: only estimates so far
    assert Ledger.read(first.root).spent == {} and Ledger.read(first.root).used() > 0
    second = beside(tmp_path, "v4", cap=80.0)
    second.cap = full_run_usd(second) * 1.2
    with pytest.raises(BudgetExceeded):
        second.submit(BOTH)


def test_a_judges_own_cap_covers_every_folder_as_well(tmp_path):
    first = beside(tmp_path, "v3", cap=80.0)
    first.submit(BOTH)
    first.collect(BOTH)
    second = beside(tmp_path, "v4", cap=80.0)
    second.judge_caps = {"openai": second.estimate_usd("openai", second.order, batch=True) * 1.2}
    with pytest.raises(BudgetExceeded) as e:
        second.submit(BOTH)
    assert "OPENAI_BUDGET_USD" in str(e.value)


def test_smoke_and_retry_replies_in_another_folder_are_counted(tmp_path):
    first = beside(tmp_path, "v3", cap=80.0)
    run_smoke(first, BOTH, 4, seed=1)
    ledger = Ledger.read(first.root)
    assert set(ledger.spent) == {"claude", "openai"} and ledger.in_flight == {}
    assert beside(tmp_path, "v4", cap=80.0).spent_total() == pytest.approx(ledger.used())


def test_status_says_which_folders_the_budget_covers(tmp_path):
    first = beside(tmp_path, "v3", cap=80.0)
    first.submit(BOTH)
    (tmp_path / "labels" / "notes").mkdir()  # not a run folder
    status = beside(tmp_path, "v4", cap=80.0).status()
    assert status["budget_covers"] == ["v3", "v4"]
    assert status["in_flight_estimate_usd"] > 0 and status["spent_usd"] == {"claude": 0, "openai": 0}
    assert run_folders(tmp_path / "labels") == [tmp_path / "labels" / "v3"]
    assert run_folders(tmp_path / "nowhere") == []


def test_a_fake_run_never_lands_in_the_real_run_folder(tmp_path, capsys):
    """Fake labels in artifacts/labels/<version> would later be read as real ones."""
    fake = tmp_path / "fake"
    assert main(["root", "--fake", str(fake), "--prompt-version", "v4"]) == 0
    assert capsys.readouterr().out.strip() == str(fake / "labels" / "v4")
    assert main(["root", "--prompt-version", "v4"]) == 0
    assert capsys.readouterr().out.strip() == str(LABELS_DIR / "v4")

    args = ["--fake", str(fake), "--prompt-version", "v4", "--prompts", str(_prompt_file(tmp_path))]
    assert main(["run", "--poll", "0", *args]) == 0
    assert (fake / "labels" / "v4" / "labels.jsonl").exists()


def _run_fake(tmp_path, split="train"):
    fake, f = tmp_path / "fake", _prompt_file(tmp_path)
    if split != "train":
        f.write_text(f.read_text().replace('"split": "train"', f'"split": "{split}"'))
    args = ["--fake", str(fake), "--prompt-version", "v4", "--prompts", str(f)]
    assert main(["run", "--poll", "0", *args]) == 0
    return fake, args


def test_a_fake_finalize_writes_beside_the_fake_run_never_into_the_dataset(tmp_path, capsys):
    fake, args = _run_fake(tmp_path)
    capsys.readouterr()
    assert main(["finalize", *args]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["labels"] == str(fake / "labels.jsonl") and out["report"] == str(fake / "LABEL-REPORT.md")
    assert all("complexity" in json.loads(line) for line in (fake / "labels.jsonl").read_text().splitlines())


def test_finalize_without_a_scale_stops_cleanly_and_writes_nothing(tmp_path, capsys):
    fake, args = _run_fake(tmp_path, split="validation")
    capsys.readouterr()
    assert main(["finalize", *args]) == 10
    assert "grid prompt of the training split" in capsys.readouterr().err
    assert not (fake / "labels.jsonl").exists() and not (fake / "LABEL-REPORT.md").exists()


def test_a_paid_command_cannot_name_a_version_other_than_the_locked_one(tmp_path, monkeypatch, capsys):
    """--prompt-version is for fake runs and free commands; real money follows the lock only."""
    args = ["--yes", "--root", str(tmp_path / "l"), "--prompts", str(_prompt_file(tmp_path))]
    lock(monkeypatch, None)
    assert main(["submit", "--prompt-version", "v4", *args]) == 8
    lock(monkeypatch, "v4")
    assert main(["run", "--prompt-version", "v3", *args]) == 8
    assert "locked" in capsys.readouterr().err and not (tmp_path / "l").exists()


def test_a_smoke_folder_moved_aside_still_counts_against_the_caps(tmp_path):
    """The runbook says to move an old smoke test aside, never to delete it: what it cost was paid."""
    lab = beside(tmp_path, "v4", cap=80.0)
    old = tmp_path / "labels" / "old-smoke-1" / "smoke"
    old.mkdir(parents=True)
    usage = {"input_tokens": 1_000_000, "output_tokens": 0}
    (old / "claude.jsonl").write_text(json.dumps({"usage": usage, "model": "claude-sonnet-5-5"}) + "\n")
    assert lab.ledger().spent.get("claude", 0) > 0


def test_v4_types_a_question_about_the_persons_own_things_as_a_lookup():
    """'what are my upcoming tasks' needs the person's calendar or task list, so it is agent_tool_use.
    Without the rule, judges split it between conversation, general_knowledge and agent_tool_use, and a
    split row teaches no type. v3 stays as it was (its bytes are pinned)."""
    from imr_training.labelling.prompt import system_prompt

    rule = "A question about the person's own calendar, tasks, reminders, messages, files or accounts"
    for version in ("v4", "v4r"):
        sp = system_prompt(version)
        assert rule in sp and "agent_tool_use" in sp.split(rule)[1].split("\n- ")[0]
        assert sp.index(rule) < sp.index("- Greetings, thanks")
    assert rule not in system_prompt("v3")
