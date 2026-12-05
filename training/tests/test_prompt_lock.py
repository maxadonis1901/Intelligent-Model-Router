"""labelling.prompt.lock_version: the bake-off's winner becomes the prompt the labelling run uses."""

import json

import pytest

from imr_training.labelling.prompt import AlreadyLocked, lock_version
from imr_training.shared import REPO_ROOT, project


@pytest.fixture
def project_file(tmp_path):
    """A copy of the real project.json, still without a locked version."""
    text = (REPO_ROOT / "project.json").read_text(encoding="utf-8")
    locked = json.loads(text)["labelling"]["prompt_version"]
    if locked is not None:  # the repo's own file is locked once the bake-off has been run
        text = text.replace(f'"prompt_version": "{locked}"', '"prompt_version": null')
    path = tmp_path / "project.json"
    path.write_text(text, encoding="utf-8")
    return path


def test_locking_changes_that_one_value_and_nothing_else(project_file):
    before = project_file.read_text(encoding="utf-8")
    lock_version("v4", project_file)
    after = project_file.read_text(encoding="utf-8")
    assert json.loads(after)["labelling"]["prompt_version"] == "v4"
    assert after == before.replace('"prompt_version": null', '"prompt_version": "v4"')
    assert len(after.splitlines()) == len(before.splitlines())  # the hand-made layout is kept


def test_locking_the_same_version_again_changes_nothing(project_file):
    lock_version("v4r", project_file)
    once = project_file.read_text(encoding="utf-8")
    lock_version("v4r", project_file)
    assert project_file.read_text(encoding="utf-8") == once


def test_a_locked_version_is_never_swapped_for_another(project_file):
    lock_version("v4", project_file)
    with pytest.raises(AlreadyLocked, match=r"already locked to v4"):
        lock_version("v3", project_file)
    assert json.loads(project_file.read_text(encoding="utf-8"))["labelling"]["prompt_version"] == "v4"


def test_only_a_known_version_can_be_locked(project_file):
    before = project_file.read_text(encoding="utf-8")
    with pytest.raises(ValueError, match="unknown judge prompt version"):
        lock_version("v9", project_file)
    assert project_file.read_text(encoding="utf-8") == before


def test_a_file_without_the_setting_is_refused_and_left_alone(tmp_path):
    path = tmp_path / "project.json"
    path.write_text('{"labelling": {}}\n', encoding="utf-8")
    with pytest.raises(ValueError, match="prompt_version"):
        lock_version("v4", path)
    assert path.read_text(encoding="utf-8") == '{"labelling": {}}\n'


def test_the_lock_is_read_at_once_not_from_a_stale_copy(project_file):
    project()  # the settings are now held in memory
    lock_version("v4", project_file)
    assert project.cache_info().currsize == 0
