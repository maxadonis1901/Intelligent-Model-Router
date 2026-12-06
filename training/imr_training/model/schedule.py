"""The learning rate over a run: a short warm-up, then a cosine decay down to a floor.

The warm-up lets AdamW gather its gradient statistics before the full rate reaches the pretrained
encoder; without it the first updates are the largest and the least informed. One LambdaLR holds
both phases, so its state is two plain numbers and loads with `torch.load(weights_only=True)`.
"""

from __future__ import annotations

import math

import torch

WARMUP_SHARE = 0.05  # of all optimizer updates


def warmup_updates(total: int, share: float = WARMUP_SHARE) -> int:
    """How many updates the warm-up lasts: `share` of the run, at least one."""
    return max(1, round(total * share))


def lr_factor(update: int, total: int, warmup: int, floor: float) -> float:
    """The share of a group's peak rate at `update` (0-based). Rises in equal steps to 1 at the last
    warm-up update, then follows half a cosine down to `floor` at the last update of the run."""
    if update < warmup:
        return (update + 1) / warmup
    progress = min(1.0, (update - warmup + 1) / max(1, total - warmup))
    return floor + (1 - floor) * 0.5 * (1 + math.cos(math.pi * progress))


def warmup_cosine(
    optimizer: torch.optim.Optimizer, total: int, min_lr: float, share: float = WARMUP_SHARE
) -> torch.optim.lr_scheduler.LambdaLR:
    """Warm-up then cosine for every parameter group: each peaks at its own rate and ends at
    `min_lr`."""
    warmup = warmup_updates(total, share)

    def for_group(peak: float):
        floor = min(1.0, min_lr / peak)
        return lambda update: lr_factor(update, total, warmup, floor)

    return torch.optim.lr_scheduler.LambdaLR(optimizer, [for_group(g["lr"]) for g in optimizer.param_groups])
