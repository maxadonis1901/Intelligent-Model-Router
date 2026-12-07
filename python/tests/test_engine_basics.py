"""Bands, the cutting rule and the output map: the same answers as training gives."""

from __future__ import annotations

import json
import random

import numpy as np
import pytest
from conftest import IN_REPO, REPO, WordTokenizer

from intelligent_model_router.config import type_names
from intelligent_model_router.engine import BAND_NAMES, BANDS, Score, band_for
from intelligent_model_router.engine.output_map import FLAT, OutputMap, OutputMapError
from intelligent_model_router.engine.truncate import fit_text

# ---- bands --------------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("value", "band"),
    [
        (0.0, "trivial"),
        (0.2, "trivial"),
        (0.2001, "simple"),
        (0.4, "simple"),
        (0.6, "moderate"),
        (0.61, "hard"),
        (0.8, "hard"),
        (0.81, "expert"),
        (1.0, "expert"),
    ],
)
def test_band_edges_belong_to_the_lower_band(value, band):
    assert band_for(value) == band


@pytest.mark.parametrize("bad", [-0.01, 1.01, float("nan")])
def test_band_outside_the_scale_is_refused(bad):
    with pytest.raises(ValueError):
        band_for(bad)


@pytest.mark.skipif(not IN_REPO, reason="needs the repo's project.json")
def test_bands_match_the_project_file():
    bands = json.loads((REPO / "project.json").read_text())["complexity_bands"]
    assert [(b["name"], b["upto"]) for b in bands] == list(BANDS)
    assert tuple(b["name"] for b in bands) == BAND_NAMES


@pytest.mark.skipif(not IN_REPO, reason="needs the repo's schema/types.json")
def test_types_match_the_schema():
    schema = json.loads((REPO / "schema" / "types.json").read_text())
    names = [t["name"] for t in schema["types"]]
    assert type_names() == names


def test_score_as_dict_is_plain_json():
    s = Score("debugging", 0.9, 0.5, 0.45, "moderate", False, (0.1, 0.2, 0.4, 0.2, 0.1))
    d = s.as_dict()
    assert json.loads(json.dumps(d)) == d
    assert d["level_probabilities"] == [0.1, 0.2, 0.4, 0.2, 0.1]


# ---- cutting long prompts -----------------------------------------------------------------------


def test_short_prompt_is_kept_whole():
    tok = WordTokenizer()
    assert fit_text("fix the navbar", tok, 10, " … ") == ("fix the navbar", False)


def test_long_prompt_keeps_start_and_end_within_budget():
    tok = WordTokenizer()
    text = " ".join(f"w{i}" for i in range(200))
    out, cut = fit_text(text, tok, 41, " … ")
    assert cut
    assert len(tok.encode(out, add_special_tokens=False)) <= 41
    assert out.startswith("w0 w1 ")
    assert out.endswith(" w198 w199")
    assert " … " in out


def test_budget_with_no_room_is_refused():
    with pytest.raises(ValueError):
        fit_text("a b c d e f g h", WordTokenizer(), 3, " … ")


def test_cutting_matches_training_exactly():
    truncate = pytest.importorskip("imr_training.model.truncate")
    rng = random.Random(7)
    words = ["fix", "the", "bug", "\n\n", "def", "f(x):", "  ", "über", "数据", "🙂", "a", "…"]
    for _ in range(300):
        text = " ".join(rng.choice(words) for _ in range(rng.randint(1, 400)))
        budget = rng.randint(12, 120)
        tok = WordTokenizer()
        assert fit_text(text, tok, budget, truncate.ELLIPSIS) == truncate.fit_text(text, tok, budget)


# ---- output map ---------------------------------------------------------------------------------

RAW = [0.0, *[0.3 + 0.4 * i / 18 for i in range(19)], 1.0]


def test_output_map_matches_numpy_interp():
    m = OutputMap(tuple(RAW))
    rng = random.Random(3)
    xs = [rng.uniform(-0.2, 1.2) for _ in range(2000)] + RAW
    for x in xs:
        assert m(x) == pytest.approx(float(np.interp(x, RAW, FLAT)), abs=1e-12)


def test_output_map_never_changes_the_order():
    m = OutputMap(tuple(RAW))
    xs = sorted(random.Random(5).uniform(0, 1) for _ in range(500))
    ys = [m(x) for x in xs]
    assert ys == sorted(ys)


def test_output_map_spreads_bunched_scores_evenly():
    m = OutputMap(tuple(RAW))
    bunched = [0.3 + 0.4 * random.Random(i).random() for i in range(5000)]
    counts = {name: 0 for name in BAND_NAMES}
    for x in bunched:
        counts[band_for(m(x))] += 1
    assert counts["trivial"] < 0.25 * 5000  # before the map, nothing at all would be outside 0.3-0.7
    for name in ("simple", "moderate", "hard"):
        assert 0.15 * 5000 <= counts[name] <= 0.30 * 5000


def test_identity_map_changes_nothing():
    m = OutputMap.identity()
    assert [m(x) for x in (0.0, 0.33, 0.5, 1.0)] == [0.0, 0.33, 0.5, 1.0]


@pytest.mark.parametrize(
    ("body", "message"),
    [
        ({"raw": RAW[:20]}, "needs 21"),
        ({"raw": [*RAW[:20], RAW[19]]}, "strictly rise"),
        ({"raw": [*RAW[:20], float("inf")]}, "finite"),
        ({"raw": "nope"}, "not a valid"),
        ({}, "not a valid"),
    ],
)
def test_broken_output_map_is_refused(tmp_path, body, message):
    (tmp_path / "output_map.json").write_text(json.dumps(body))
    with pytest.raises(OutputMapError, match=message):
        OutputMap.load(tmp_path)


def test_missing_output_map_says_so(tmp_path):
    with pytest.raises(OutputMapError, match="missing"):
        OutputMap.load(tmp_path)


def test_training_output_map_and_ours_agree():
    training = pytest.importorskip("imr_training.model.output_map")
    theirs = training.OutputMap(tuple(RAW), 0)
    ours = OutputMap(tuple(RAW))
    for x in np.linspace(-0.1, 1.1, 241):
        assert ours(float(x)) == pytest.approx(float(theirs(float(x))), abs=1e-12)
