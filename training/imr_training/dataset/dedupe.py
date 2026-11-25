"""Exact and near-duplicate removal (docs/SPEC.md, Step 1, "Clean" and "Split").

Exact: a hash of the lowercased text with punctuation and whitespace removed.
Near: MinHash over word 3-shingles with banded LSH, confirmed by the estimated Jaccard similarity.
Records are processed in order and the first of a duplicate group is kept, so callers control which
one survives by ordering their input. Deterministic: no Python hash(), only blake2b.
"""

from __future__ import annotations

import hashlib
import re
from collections import defaultdict
from collections.abc import Iterable, Sequence

import numpy as np

NUM_PERM = 64
BANDS = 16  # 16 bands x 4 rows: pairs above roughly 0.5 Jaccard become candidates
ROWS = NUM_PERM // BANDS
THRESHOLD = 0.8  # estimated Jaccard at or above this counts as a near-duplicate

_PRIME = np.uint64((1 << 61) - 1)
_MASK32 = np.uint64(0xFFFFFFFF)
_rng = np.random.default_rng(20261125)
_A = _rng.integers(1, (1 << 31) - 1, size=NUM_PERM, dtype=np.uint64)
_B = _rng.integers(0, (1 << 31) - 1, size=NUM_PERM, dtype=np.uint64)
_TOKEN = re.compile(r"\w+")


def normalise_for_hash(text: str) -> str:
    return " ".join(_TOKEN.findall(text.lower()))


def exact_key(text: str) -> str:
    return hashlib.blake2b(normalise_for_hash(text).encode(), digest_size=16).hexdigest()


def _h32(s: str) -> int:
    return int.from_bytes(hashlib.blake2b(s.encode(), digest_size=4).digest(), "little")


def shingles(text: str, k: int = 3) -> set[str]:
    words = _TOKEN.findall(text.lower())
    if len(words) < k:
        return {" ".join(words)} if words else set()
    return {" ".join(words[i : i + k]) for i in range(len(words) - k + 1)}


def signature(text: str) -> np.ndarray:
    hashes = np.fromiter((_h32(s) for s in shingles(text)), dtype=np.uint64)
    if hashes.size == 0:
        return np.full(NUM_PERM, np.iinfo(np.uint64).max, dtype=np.uint64)
    # (a*x + b) mod p over all permutations at once, kept in 32 bits
    perm = (np.outer(hashes, _A) + _B) % _PRIME & _MASK32
    return perm.min(axis=0)


def similarity(sig_a: np.ndarray, sig_b: np.ndarray) -> float:
    return float(np.mean(sig_a == sig_b))


def dedupe(texts: Sequence[str], *, near: bool = True, exempt: Iterable[int] = ()) -> tuple[list[int], dict]:
    """Return the indices to keep (in input order) and counts of what was dropped.

    `exempt` indices skip the near-duplicate check (still checked for exact duplicates); used for the
    short agent prompts, which are near-duplicates by design and are kept apart by split grouping.
    """
    exempt = set(exempt)
    seen_exact: set[str] = set()
    buckets: dict[tuple[int, bytes], list[int]] = defaultdict(list)
    sigs: dict[int, np.ndarray] = {}
    keep: list[int] = []
    stats = {"exact": 0, "near": 0}
    for i, text in enumerate(texts):
        key = exact_key(text)
        if key in seen_exact:
            stats["exact"] += 1
            continue
        if not near or i in exempt:
            seen_exact.add(key)
            keep.append(i)
            continue
        sig = signature(text)
        bands = [(b, sig[b * ROWS : (b + 1) * ROWS].tobytes()) for b in range(BANDS)]
        candidates = {j for band in bands for j in buckets.get(band, ())}
        if any(similarity(sig, sigs[j]) >= THRESHOLD for j in candidates):
            stats["near"] += 1
            continue
        seen_exact.add(key)
        sigs[i] = sig
        for band in bands:
            buckets[band].append(i)
        keep.append(i)
    return keep, stats
