"""Part 5: warm-up, a check on validation after every epoch, the best epoch kept, a resume that
survives a moved folder, and a speed estimate early in the run."""

from __future__ import annotations

import json
import math
import random

import pytest
import torch

from imr_training.model.schedule import lr_factor, warmup_cosine, warmup_updates
from imr_training.model.train import ResumableLoop, RunConfig, tree_sha256, validation_grid
from imr_training.model.validation import read_records

# ------------------------------------------------------------------ the schedule


def test_the_learning_rate_warms_up_then_decays_to_its_floor():
    total, warmup, floor = 200, 10, 0.01
    f = [lr_factor(u, total, warmup, floor) for u in range(total)]
    assert 0 < f[0] < f[1] < f[warmup - 1] == pytest.approx(1.0)
    after = f[warmup - 1 :]
    assert all(a >= b for a, b in zip(after, after[1:], strict=False))
    assert after[-1] == pytest.approx(floor, abs=1e-3) and min(f) >= floor - 1e-12


def test_warm_up_is_a_twentieth_of_the_run_and_never_zero():
    assert warmup_updates(1000) == 50
    assert warmup_updates(3) == 1


def test_every_group_peaks_at_its_own_rate_and_ends_at_the_same_floor():
    params = [torch.nn.Parameter(torch.zeros(1)) for _ in range(2)]
    opt = torch.optim.AdamW([{"params": [params[0]], "lr": 1e-3}, {"params": [params[1]], "lr": 1e-4}])
    sched = warmup_cosine(opt, total=100, min_lr=1e-6)
    seen = []
    for _ in range(100):
        seen.append([g["lr"] for g in opt.param_groups])
        opt.step()
        sched.step()
    assert max(s[0] for s in seen) == pytest.approx(1e-3) and max(s[1] for s in seen) == pytest.approx(1e-4)
    assert seen[-1] == pytest.approx([1e-6, 1e-6], rel=0.05)


def test_the_schedule_saves_and_loads_with_the_safe_loader(tmp_path):
    def make():
        p = torch.nn.Parameter(torch.zeros(1))
        opt = torch.optim.AdamW([p], lr=1e-3)
        return opt, warmup_cosine(opt, total=50, min_lr=1e-6)

    opt, sched = make()
    for _ in range(7):
        opt.step()
        sched.step()
    torch.save(sched.state_dict(), tmp_path / "s.pt")
    opt2, sched2 = make()
    sched2.load_state_dict(torch.load(tmp_path / "s.pt", weights_only=True))
    for _ in range(3):
        for o, s in ((opt, sched), (opt2, sched2)):
            o.step()
            s.step()
    assert opt.param_groups[0]["lr"] == opt2.param_groups[0]["lr"]


# ------------------------------------------------------------------ the loop


def _setup(tmp_path, *, validate=None, epochs=3, log=None, clock=None, eta_after=20):
    torch.manual_seed(0)
    model = torch.nn.Sequential(torch.nn.Linear(4, 8), torch.nn.Tanh(), torch.nn.Linear(8, 1))
    xs = torch.randn(37, 4, generator=torch.Generator().manual_seed(1))
    items = [(x, x.sum().unsqueeze(0)) for x in xs]

    def loss_fn(chunk, epoch, order_rng: random.Random):
        assert model.training, "the loop must hand the model back in training mode"
        order_rng.random()
        x = torch.stack([c[0] for c in chunk])
        y = torch.stack([c[1] for c in chunk])
        return ((model(x + torch.randn(x.shape) * 0.01) - y) ** 2).mean()

    loop = ResumableLoop(
        model,
        [{"params": list(model.parameters()), "lr": 1e-2}],
        items,
        loss_fn,
        epochs=epochs,
        micro_batch=4,
        grad_accum=3,
        seed=7,
        state_path=tmp_path / "resume" / "state.pt",
        identity={"run": 1},
        save_every=2,
        validate=validate(model) if validate else None,
        best_path=tmp_path / "best" / "weights.pt",
        log=log or (lambda s: None),
        clock=clock or (lambda: 0.0),
        eta_after=eta_after,
    )
    return model, loop


def _params(model):
    return torch.cat([p.detach().flatten() for p in model.parameters()])


def noisy(scores):
    """A check that returns `scores` in turn, after disturbing every random generator and the
    model's mode, the way a careless evaluation would."""

    def make(model):
        left = list(scores)

        def check():
            model.eval()
            torch.randn(5)
            random.random()
            return left.pop(0)

        return check

    return make


def test_a_check_on_validation_changes_nothing_about_the_training(tmp_path):
    plain_model, plain = _setup(tmp_path / "a")
    assert plain.run()
    checked_model, checked = _setup(tmp_path / "b", validate=noisy([0.1, 0.2, 0.3]))
    assert checked.run()
    assert torch.equal(_params(plain_model), _params(checked_model))
    assert checked.scores == [0.1, 0.2, 0.3] and checked.best == {"epoch": 3, "score": 0.3}


def test_the_final_model_is_the_best_epoch_not_the_last(tmp_path):
    kept = {}

    def remember(model):
        check = noisy([0.4, 0.9, 0.2])(model)

        def wrapped():
            kept[len(kept) + 1] = _params(model).clone()
            return check()

        return wrapped

    model, loop = _setup(tmp_path, validate=remember)
    assert loop.run()
    assert loop.best == {"epoch": 2, "score": 0.9}
    assert torch.equal(_params(model), kept[2]) and not torch.equal(kept[2], kept[3])
    assert (tmp_path / "best" / "weights.pt").exists()


def test_a_resumed_run_with_checks_matches_an_uninterrupted_one(tmp_path):
    full_model, full = _setup(tmp_path / "a", validate=noisy([0.5, 0.7, 0.6]))
    assert full.run()
    _, first = _setup(tmp_path / "b", validate=noisy([0.5, 0.7, 0.6]))
    assert not first.run(stop_after=6)  # one epoch and a check behind it, then into epoch 2
    model, second = _setup(tmp_path / "b", validate=noisy([0.7, 0.6]))
    assert second.resume() and second.run()
    assert torch.equal(_params(model), _params(full_model))
    assert second.scores == full.scores and second.best == full.best == {"epoch": 2, "score": 0.7}


def test_the_speed_and_the_finish_time_are_printed_after_the_first_updates(tmp_path):
    lines, ticks = [], iter(range(0, 10_000, 3))
    _, loop = _setup(tmp_path, log=lines.append, clock=lambda: float(next(ticks)), eta_after=5)
    loop.run(stop_after=6)
    speed = [line for line in lines if "per update" in line]
    assert len(speed) == 1
    assert f"{loop.total - 5:,} updates left" in speed[0] and "finish around" in speed[0]


# ------------------------------------------------------------------ the run's identity


def test_moving_the_files_does_not_change_the_run(tmp_path):
    a = RunConfig(out="x", data="/a/train.jsonl", validation="/a/v.jsonl", base="/a/base").identity()
    b = RunConfig(out="y", data="/b/train.jsonl", validation="/b/v.jsonl", base="/b/base").identity()
    assert a == b


def test_a_folder_is_known_by_its_contents_not_its_place(tmp_path):
    for name in ("one", "two"):
        (tmp_path / name / "sub").mkdir(parents=True)
        (tmp_path / name / "config.json").write_text("{}")
        (tmp_path / name / "sub" / "w.bin").write_bytes(b"\x00\x01")
    assert tree_sha256(tmp_path / "one") == tree_sha256(tmp_path / "two")
    (tmp_path / "two" / "sub" / "w.bin").write_bytes(b"\x00\x02")
    assert tree_sha256(tmp_path / "one") != tree_sha256(tmp_path / "two")


# ------------------------------------------------------------------ what the check reads


def _record(kind, target, guess, k):
    logits = [10.0 if i == guess else 0.0 for i in range(k)]
    return (kind, logits, [1.0 if i == target else 0.0 for i in range(k)], k)


def test_a_model_that_orders_and_types_every_prompt_right_scores_one():
    records = [_record(1, i % 5, i % 5, 5) for i in range(20)] + [_record(0, 3, 3, 24) for _ in range(10)]
    v = read_records(records)
    assert v.rank == pytest.approx(1.0) and v.type_accuracy == 1.0 and v.score == pytest.approx(1.0)
    assert len(v.complexity) == 20 and all(0 <= c <= 1 for c in v.complexity)


def test_the_score_is_the_mean_of_order_and_type_and_the_lines_show_the_spread():
    records = [_record(1, i % 5, (i * 3) % 5, 5) for i in range(50)]
    records += [_record(0, 1, 1, 24), _record(0, 1, 2, 24)]
    v = read_records(records)
    assert v.type_accuracy == 0.5
    assert v.score == pytest.approx((v.rank + 0.5) / 2)
    text = "\n".join(v.lines(epoch=2, of=3))
    assert "epoch 2/3" in text and "trivial" in text and "expert" in text


def test_without_type_items_the_score_is_the_order_alone():
    v = read_records([_record(1, i % 5, i % 5, 5) for i in range(10)])
    assert v.type_accuracy is None and v.score == pytest.approx(v.rank)
    assert not math.isnan(v.score)


def test_the_output_map_is_fitted_on_the_balanced_validation_prompts_only(tmp_path):
    rows = [
        {"id": "a", "split": "validation", "pool": "grid", "text": "grid prompt"},
        {"id": "b", "split": "validation", "pool": "short_ask", "text": "short ask"},
        {"id": "c", "split": "test", "pool": "grid", "text": "test prompt"},
        {"id": "d", "split": "validation", "text": "older row without a pool"},
        {"id": "e", "split": "validation", "pool": "grid", "text": "not answered"},
    ]
    path = tmp_path / "questions.jsonl"
    path.write_text("".join(json.dumps(r) + "\n" for r in rows))
    assert validation_grid({"a", "b", "c", "d"}, path) == ["grid prompt", "older row without a pool"]
