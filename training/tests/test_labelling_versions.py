"""Judge prompt versions end to end: each judge sends its version's prompt, replies are parsed in that
version's format, and a run folder belongs to one version for good."""

import json

import pytest

from imr_training.labelling import prompt as prompt_module
from imr_training.labelling.__main__ import main
from imr_training.labelling.anthropic_judge import AnthropicJudge
from imr_training.labelling.bakeoff.sample import pick_spread
from imr_training.labelling.costs import reply_cost
from imr_training.labelling.judge import FakeJudge, OutOfCredits, fake_label
from imr_training.labelling.openai_judge import OpenAIJudge
from imr_training.labelling.parse import parse_label
from imr_training.labelling.pipeline import (
    LABELS_DIR,
    Labeller,
    Prompt,
    VersionMismatch,
    load_prompts,
    run_folders,
    spent_usd,
)
from imr_training.labelling.prompt import (
    VERSIONS,
    NoVersionChosen,
    default_version,
    reply_limit,
    system_prompt,
)
from imr_training.labelling.run import label_all
from imr_training.shared import type_names

TYPES = type_names()
BOTH = ["claude", "openai"]


def prompts(n=12):
    return [Prompt(f"imr-{i:04d}", f"prompt number {i} " * 3, TYPES[i % 23], "train") for i in range(n)]


def make(tmp_path, version, n=12, root="labels", **fake):
    judges = {
        name: FakeJudge(name, model, version=version, **fake.get(name, {}))
        for name, model in (("claude", "fake-a"), ("openai", "fake-b"))
    }
    return Labeller(tmp_path / root, judges, prompts(n))


def lock(monkeypatch, version):
    """Pretend project.json names this version (None: nothing locked yet)."""
    labelling = {"prompt_version": version} if version else {}
    monkeypatch.setattr(prompt_module, "project", lambda: {"labelling": labelling})


# ------------------------------------------------------------------ which version


def test_no_version_until_one_is_locked(monkeypatch):
    lock(monkeypatch, None)
    with pytest.raises(NoVersionChosen) as e:
        default_version()
    assert "start_bakeoff.sh" in str(e.value)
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
    judge = FakeJudge("claude", "fake-a", version=version)
    assert judge.version == version and judge.output_limit == reply_limit(version)
    assert judge.label_one("imr-1", "x").text == fake_label("claude", "imr-1", version)


# ------------------------------------------------------------------ a run folder has one version


@pytest.mark.parametrize("version", VERSIONS)
def test_full_run_keeps_criteria_and_reasons(version, tmp_path):
    lab = make(tmp_path, version, claude={"bad_first": {"imr-0003"}}, openai={"bad_always": {"imr-0007"}})
    assert lab.version == version
    label_all(lab, BOTH, poll=0)
    st = lab.status()["judges"]
    assert st["claude"]["valid"] == 12 and (st["openai"]["valid"], st["openai"]["failed"]) == (11, 1)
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
    label_all(lab, BOTH, poll=0)
    assert json.loads(lab.manifest_path.read_text()) == {"prompt_version": "v4"}
    assert {r["prompt_version"] for name in BOTH for r in lab.replies(name)} == {"v4"}
    for other in ("v3", "v4r"):
        with pytest.raises(VersionMismatch) as e:
            make(tmp_path, other)
        assert "v4" in str(e.value) and other in str(e.value)
    assert make(tmp_path, "v4").status()["done"] == 12  # the same version resumes


def test_the_first_save_claims_the_folder_even_when_the_run_stops(tmp_path):
    """Replies saved before a stop must never be read under another judge prompt."""
    lab = make(tmp_path, "v4r", openai={"credits": 3})
    with pytest.raises(OutOfCredits):
        label_all(lab, BOTH, poll=0)
    assert json.loads(lab.manifest_path.read_text())["prompt_version"] == "v4r"
    rows = lab.replies("claude")
    assert rows and {r["prompt_version"] for r in rows} == {"v4r"}
    label = parse_label(rows[0]["text"], "v4r")
    assert label.criteria is not None and label.reason.startswith("Fake reason")
    with pytest.raises(VersionMismatch):
        make(tmp_path, "v4")


def test_two_judges_must_share_a_version(tmp_path):
    judges = {
        "claude": FakeJudge("claude", "fake-a", version="v4"),
        "openai": FakeJudge("openai", "fake-b", version="v3"),
    }
    with pytest.raises(VersionMismatch):
        Labeller(tmp_path / "labels", judges, prompts())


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
    assert main(["run", *args]) == 8
    err = capsys.readouterr().err
    assert "start_bakeoff.sh" in err and not (tmp_path / "l").exists()
    assert main(["run", "--prompt-version", "v4", *args]) == 0
    assert json.loads((tmp_path / "l" / "manifest.json").read_text())["prompt_version"] == "v4"
    capsys.readouterr()
    # the same folder under another version: refused, nothing sent
    assert main(["run", "--prompt-version", "v3", *args]) == 9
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
        name: FakeJudge(name, model, version="v4")
        for name, model in (("claude", "fake-a"), ("openai", "fake-b"))
    }
    lab = Labeller(tmp_path / "labels", judges, loaded)
    label_all(lab, BOTH, poll=0)
    lab.build("claude", "openai")
    labels = {json.loads(x)["id"]: json.loads(x) for x in (tmp_path / "labels" / "labels.jsonl").open()}
    assert {i: r["pool"] for i, r in labels.items()} == {
        "a": "grid",
        "b": "short_ask",
        "c": "followup",
        "d": "grid",
    }


def test_the_spread_sample_keeps_to_the_grid(tmp_path):
    """One prompt per type and level; a pool's hints are placeholders and would crowd one cell."""
    grid = [Prompt(f"g{i}", "x", TYPES[i % 23], "train", f"L{1 + i % 5}") for i in range(230)]
    asks = [Prompt(f"s{i}", "x", "conversation", "train", "L1", "short_ask") for i in range(50)]
    chosen = pick_spread(grid + asks, 115, seed=1)
    assert len(chosen) == 115 and {p.pool for p in chosen} == {"grid"}
    assert len(pick_spread(asks, 10, seed=1)) == 10  # nothing but a pool: still a sample


# ------------------------------------------------------------------ run folders side by side, no cap


def beside(tmp_path, version, parent="labels", **fake):
    """A run of `version` in <parent>/<version>, as the CLI lays run folders out."""
    judges = {
        name: FakeJudge(name, model, version=version, **fake.get(name, {}))
        for name, model in (("claude", "fake-a"), ("openai", "fake-b"))
    }
    return Labeller(tmp_path / parent / version, judges, prompts())


def test_a_run_beside_a_paid_one_still_sends_everything(tmp_path):
    """No cap is shared between folders any more: what one version spent never holds another back."""
    first = beside(tmp_path, "v3")
    label_all(first, BOTH, poll=0)
    second = beside(tmp_path, "v4")
    label_all(second, BOTH, poll=0)
    assert second.status()["done"] == 12
    paid = spent_usd(first.root, second.root)
    assert paid["claude"] == pytest.approx(first.spent("claude") + second.spent("claude"))
    assert second.spent() > 0 and first.spent() > 0  # each folder reports its own


def test_retry_replies_are_counted_in_what_was_spent(tmp_path):
    """An unreadable reply is billed too, so a retry costs twice and both calls count."""
    first = beside(tmp_path, "v3", claude={"bad_first": {"imr-0001"}})
    label_all(first, BOTH, poll=0)
    rows = first.replies("claude")
    assert len(rows) == 13 and [r["attempt"] for r in rows if r["prompt_id"] == "imr-0001"] == [1, 2]
    assert first.spent("claude") == pytest.approx(sum(reply_cost(r["usage"], r["model"]) for r in rows))
    assert first.spent("claude") > first.spent("openai")


def test_status_names_what_was_spent_and_no_cap(tmp_path):
    first = beside(tmp_path, "v3")
    label_all(first, BOTH, poll=0)
    (tmp_path / "labels" / "notes").mkdir()  # not a run folder
    status = beside(tmp_path, "v4").status()
    assert status["spent_usd"] == {"claude": 0, "openai": 0}
    assert not {"budget_covers", "in_flight_estimate_usd", "cap_usd"} & set(status)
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
    assert main(["run", "--prompt-version", "v4", *args]) == 8
    lock(monkeypatch, "v4")
    assert main(["run", "--prompt-version", "v3", *args]) == 8
    assert "locked" in capsys.readouterr().err and not (tmp_path / "l").exists()


def test_a_run_folder_moved_aside_is_still_a_run_folder_with_its_spend(tmp_path):
    """A folder with saved replies counts even without its run record: what it cost was paid."""
    old = tmp_path / "labels" / "old-v4" / "replies"
    old.mkdir(parents=True)
    usage = {"input_tokens": 1_000_000, "output_tokens": 0}
    (old / "claude.jsonl").write_text(json.dumps({"usage": usage, "model": "claude-sonnet-5-5"}) + "\n")
    assert run_folders(tmp_path / "labels") == [old.parent]
    assert spent_usd(*run_folders(tmp_path / "labels"))["claude"] == pytest.approx(2.0)  # $2 per M input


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
