from imr_training import shared


def test_twenty_four_types_in_fixed_order():
    names = shared.type_names()
    assert len(names) == 24
    assert names[0] == "frontend_ui"
    assert names[-1] == "other"
    assert len(set(names)) == 24


def test_grid_types_exclude_other():
    grid = shared.grid_types()
    assert len(grid) == 23
    assert "other" not in grid


def test_every_type_has_a_description():
    descs = shared.type_descriptions()
    assert all(descs[name].strip() for name in shared.type_names())


def test_grid_arithmetic_matches_brief():
    cfg = shared.dataset_config()
    assert cfg["per_type"] * len(shared.grid_types()) + cfg["short_followups"] == cfg["total"] == 30000
    assert cfg["per_cell"] * len(shared.levels()) == cfg["per_type"]
    assert sum(cfg["splits"].values()) == cfg["total"]


def test_bands_follow_rubric():
    assert shared.band_for(0.0) == "trivial"
    assert shared.band_for(0.20) == "trivial"
    assert shared.band_for(0.21) == "simple"
    assert shared.band_for(0.47) == "moderate"
    assert shared.band_for(0.8) == "hard"
    assert shared.band_for(1.0) == "expert"
