"""The training loop resumes exactly where it stopped (IMR-38)."""

from __future__ import annotations

import random

import pytest
import torch

from imr_training.model.train import ResumableLoop, RunConfig, updates_per_epoch


def _setup(tmp_path, identity=None, epochs=2):
    torch.manual_seed(0)
    model = torch.nn.Sequential(torch.nn.Linear(4, 8), torch.nn.Tanh(), torch.nn.Linear(8, 1))
    g = torch.Generator().manual_seed(1)
    xs = torch.randn(37, 4, generator=g)
    items = [(x, x.sum().unsqueeze(0)) for x in xs]
    groups = [
        {"params": list(model[0].parameters()), "lr": 1e-2},
        {"params": list(model[2].parameters()), "lr": 3e-2},
    ]

    def loss_fn(chunk, epoch, order_rng: random.Random):
        order_rng.random()  # the loop's own RNG must be restored on resume too
        x = torch.stack([c[0] for c in chunk])
        y = torch.stack([c[1] for c in chunk])
        noise = torch.randn(x.shape) * 0.01  # uses torch's global RNG, also restored
        return ((model(x + noise) - y) ** 2).mean()

    loop = ResumableLoop(
        model,
        groups,
        items,
        loss_fn,
        epochs=epochs,
        micro_batch=4,
        grad_accum=3,
        seed=7,
        state_path=tmp_path / "resume" / "state.pt",
        identity=identity or {"run": 1},
        save_every=2,
        log=lambda s: None,
    )
    return model, loop


def _params(model):
    return torch.cat([p.detach().flatten() for p in model.parameters()])


def test_updates_per_epoch():
    assert updates_per_epoch(37, 4, 3) == 4  # 10 micro-steps -> windows of 3, 3, 3, 1


def test_resume_matches_an_uninterrupted_run(tmp_path):
    full_model, full = _setup(tmp_path / "a")
    assert full.run()
    ref = _params(full_model)

    _, first = _setup(tmp_path / "b")
    assert not first.run(stop_after=3)  # stops mid-epoch 1
    _, second = _setup(tmp_path / "b")
    assert second.resume()
    assert not second.run(stop_after=3)  # crosses into epoch 2, stops again
    model, third = _setup(tmp_path / "b")
    assert third.resume() and third.run()
    assert torch.allclose(_params(model), ref, atol=1e-6)
    assert third.history == pytest.approx(full.history)
    assert third.updates == full.updates == 8


def test_resume_refuses_another_runs_state(tmp_path):
    _, loop = _setup(tmp_path)
    loop.run(stop_after=1)
    _, other = _setup(tmp_path, identity={"run": 2})
    with pytest.raises(SystemExit):
        other.resume()


def test_fresh_run_has_nothing_to_resume(tmp_path):
    _, loop = _setup(tmp_path)
    assert not loop.resume()


def test_identity_ignores_device_and_stop():
    a = RunConfig(out="x", device="cpu", stop_after=5).identity()
    b = RunConfig(out="y", device="mps").identity()
    assert a == b
    assert RunConfig(out="x", epochs=1).identity() != b
