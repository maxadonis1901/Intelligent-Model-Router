"""Finding the model: a local folder, the download, the cache, offline mode, and clear errors."""

from __future__ import annotations

from pathlib import Path

import pytest
from conftest import write_model_folder
from huggingface_hub.errors import (
    GatedRepoError,
    LocalEntryNotFoundError,
    RepositoryNotFoundError,
    RevisionNotFoundError,
)

from intelligent_model_router.engine import source
from intelligent_model_router.engine.source import (
    DEFAULT_REPO,
    DEFAULT_REVISION,
    ModelError,
    ModelFiles,
    ModelSource,
    is_cached,
    resolve,
)


class FakeHub:
    """Stands in for snapshot_download: `online` and `cache` say what each mode returns or raises."""

    def __init__(self, online, cache):
        self.online, self.cache = online, cache
        self.calls: list[bool] = []

    def __call__(self, src, *, local_only, progress):
        self.calls.append(local_only)
        result = self.cache if local_only else self.online
        if isinstance(result, Exception):
            raise result
        return result


def _hub_error(cls, message="nope"):
    try:
        return cls(message)
    except TypeError:  # some take a response; the message is all these tests need
        err = cls.__new__(cls)
        Exception.__init__(err, message)
        return err


@pytest.fixture
def hub(monkeypatch):
    def install(online, cache):
        fake = FakeHub(online, cache)
        monkeypatch.setattr(source, "_download", fake)
        return fake

    return install


def test_defaults_point_at_the_pinned_model():
    s = ModelSource()
    assert s.repo == DEFAULT_REPO
    assert len(s.revision) == 40 and s.revision == DEFAULT_REVISION
    assert not s.offline and s.path is None


def test_from_config_reads_the_config_block():
    s = ModelSource.from_config({"repo": "me/m", "revision": "abc", "path": None, "offline": True})
    assert (s.repo, s.revision, s.path, s.offline) == ("me/m", "abc", None, True)
    assert ModelSource.from_config(None) == ModelSource()
    assert ModelSource.from_config({"revision": "pinned"}).revision == DEFAULT_REVISION


def test_local_path_skips_hugging_face(model_folder, hub):
    fake = hub(RuntimeError("must not be called"), RuntimeError("must not be called"))
    assert resolve(ModelSource(path=str(model_folder))) == model_folder
    assert fake.calls == []


def test_local_path_with_missing_files_names_them(tmp_path):
    folder = write_model_folder(tmp_path / "m")
    (folder / "output_map.json").unlink()
    with pytest.raises(ModelError, match="missing output_map.json"):
        resolve(ModelSource(path=str(folder)))


def test_local_path_that_is_not_a_folder(tmp_path):
    with pytest.raises(ModelError, match="is not a folder"):
        resolve(ModelSource(path=str(tmp_path / "nowhere")))


def test_a_pinned_commit_already_downloaded_never_goes_online(model_folder, hub):
    """A commit never changes, so a complete downloaded copy is the model: starting needs no network."""
    fake = hub(RuntimeError("went online"), model_folder)
    assert resolve(ModelSource()) == model_folder
    assert fake.calls == [True]


def test_a_pinned_commit_not_downloaded_yet_is_downloaded(model_folder, hub):
    fake = hub(model_folder, _hub_error(LocalEntryNotFoundError))
    assert resolve(ModelSource()) == model_folder
    assert fake.calls == [True, False]


def test_a_pinned_commit_with_a_partial_download_is_downloaded_again(tmp_path, model_folder, hub):
    partial = write_model_folder(tmp_path / "partial")
    (partial / "model.safetensors").unlink()
    fake = hub(model_folder, partial)
    assert resolve(ModelSource()) == model_folder
    assert fake.calls == [True, False]


def test_a_branch_is_asked_for_online_even_when_downloaded(model_folder, hub):
    """A branch such as main moves, so the hub is asked which commit it names now."""
    fake = hub(model_folder, model_folder)
    assert resolve(ModelSource(revision="main")) == model_folder
    assert fake.calls == [False]


def test_network_trouble_falls_back_to_the_cache(model_folder, hub):
    fake = hub(ConnectionError("no route to host"), model_folder)
    assert resolve(ModelSource(revision="main")) == model_folder
    assert fake.calls == [False, True]


def test_network_trouble_and_no_cache_says_what_to_do(hub):
    hub(ConnectionError("no route to host"), _hub_error(LocalEntryNotFoundError))
    with pytest.raises(ModelError, match="Check your connection"):
        resolve(ModelSource())


def test_offline_never_goes_online(model_folder, hub):
    fake = hub(RuntimeError("went online"), model_folder)
    assert resolve(ModelSource(offline=True)) == model_folder
    assert fake.calls == [True]


def test_offline_and_not_downloaded_says_run_download(hub):
    hub(RuntimeError("went online"), _hub_error(LocalEntryNotFoundError))
    with pytest.raises(ModelError, match="imr download"):
        resolve(ModelSource(offline=True))


@pytest.mark.parametrize(
    ("error", "message"),
    [
        (RepositoryNotFoundError, "hf auth login"),
        (GatedRepoError, "accept its terms"),
        (RevisionNotFoundError, "no revision"),
    ],
)
def test_hub_refusals_are_explained_and_not_hidden_by_the_cache(model_folder, hub, error, message):
    fake = hub(_hub_error(error), model_folder)
    with pytest.raises(ModelError, match=message):
        resolve(ModelSource(revision="main"))
    assert fake.calls == [False]


def test_private_model_error_mentions_the_token_but_never_its_value(hub, monkeypatch):
    monkeypatch.setenv("HF_TOKEN", "hf_secret_value_123")
    hub(_hub_error(RepositoryNotFoundError), _hub_error(LocalEntryNotFoundError))
    with pytest.raises(ModelError) as info:
        resolve(ModelSource())
    assert "HF_TOKEN" in str(info.value)
    assert "hf_secret_value_123" not in str(info.value)


def test_incomplete_download_is_refused(tmp_path, hub):
    folder = write_model_folder(tmp_path / "m")
    (folder / "model.safetensors").unlink()
    hub(folder, folder)
    with pytest.raises(ModelError, match="missing model.safetensors"):
        resolve(ModelSource())


def test_is_cached_never_goes_online(model_folder, hub):
    fake = hub(RuntimeError("went online"), model_folder)
    assert is_cached(ModelSource()) == model_folder
    assert fake.calls == [True]
    hub(RuntimeError("went online"), _hub_error(LocalEntryNotFoundError))
    assert is_cached(ModelSource()) is None
    assert is_cached(ModelSource(path=str(model_folder))) == model_folder


def test_model_files_reads_questions_and_budget(model_folder):
    files = ModelFiles.read(model_folder)
    assert files.budget == 40
    assert files.ellipsis == " … "
    assert files.levels == 5
    assert len(files.type_names) == 24


@pytest.mark.parametrize(
    ("name", "body", "message"),
    [
        (
            "truncation.json",
            '{"rule": "keep_start", "ellipsis": "", "budget_tokens": 5}',
            "unknown cutting rule",
        ),
        ("truncation.json", '{"rule": "keep_ends"}', "not as expected"),
        ("questions.json", '{"type": {"type": "score"}}', "not as expected"),
        ("questions.json", "not json", "cannot read"),
    ],
)
def test_broken_model_settings_are_refused(model_folder: Path, name, body, message):
    (model_folder / name).write_text(body)
    with pytest.raises(ModelError, match=message):
        ModelFiles.read(model_folder)


def test_default_config_uses_the_pinned_model():
    from intelligent_model_router import load_config

    config = load_config(env={}, use_files=False)
    assert ModelSource.from_config(config.data["model_source"]) == ModelSource()


def test_config_can_follow_a_branch_instead():
    from intelligent_model_router import load_config

    config = load_config(env={"IMR_MODEL_REVISION": "main"}, use_files=False)
    assert ModelSource.from_config(config.data["model_source"]).revision == "main"
