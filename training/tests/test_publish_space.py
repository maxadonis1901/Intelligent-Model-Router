"""publish_space: the Space's files, dry run without network, token check, one confirmation, no tests sent."""

from __future__ import annotations

import io

import pytest
import yaml

from imr_training import publish_space


class FakeApi:
    def __init__(self):
        self.calls = []

    def whoami(self, token=None):
        return {"name": "someone"}

    def create_repo(self, repo_id, **kw):
        self.calls.append(("create", repo_id, kw))

    def upload_folder(self, **kw):
        self.calls.append(("upload", kw["repo_id"], kw))


def test_the_real_space_folder_has_every_file_and_a_valid_card():
    for f in publish_space.FILES:
        assert (publish_space.SPACE / f).exists(), f
    text = (publish_space.SPACE / "README.md").read_text()
    meta = yaml.safe_load(text.split("---")[1])
    assert meta["sdk"] == "gradio" and meta["app_file"] == "app.py"
    assert len(meta["short_description"]) <= 60
    assert "intelligent-model-router" in (publish_space.SPACE / "requirements.txt").read_text()


def test_dry_run_lists_the_files_and_uploads_nothing():
    out = io.StringIO()
    r = publish_space.publish_space(dry_run=True, out=out, ask=lambda q: pytest.fail("asked"))
    assert r == {"uploaded": False, "repo": "<your-hf-name>/intelligent-model-router", "files": 4}
    assert "app.py" in out.getvalue() and "Dry run" in out.getvalue()


def test_missing_token_explains_where_it_goes(monkeypatch):
    monkeypatch.setattr(publish_space, "token_from_env", lambda: None)
    with pytest.raises(SystemExit, match="HF_TOKEN"):
        publish_space.publish_space(api=FakeApi(), out=io.StringIO())


def test_uploads_a_public_gradio_space_without_the_tests_after_yes():
    api = FakeApi()
    r = publish_space.publish_space(api=api, token="t", ask=lambda q: "yes", out=io.StringIO())
    assert r["uploaded"] and r["repo"] == "someone/intelligent-model-router"
    (create, repo, ckw), (upload, _, ukw) = api.calls
    assert ckw["repo_type"] == "space" and ckw["space_sdk"] == "gradio" and ckw["private"] is False
    assert ukw["repo_type"] == "space" and set(ukw["allow_patterns"]) == set(publish_space.FILES)
    assert not any("test" in p for p in ukw["allow_patterns"])


def test_no_upload_without_yes():
    api = FakeApi()
    r = publish_space.publish_space(api=api, token="t", ask=lambda q: "no", out=io.StringIO())
    assert not r["uploaded"] and api.calls == []


def test_a_space_folder_missing_a_file_is_refused(tmp_path):
    (tmp_path / "app.py").write_text("")
    with pytest.raises(SystemExit, match="missing"):
        publish_space.publish_space(dry_run=True, folder=tmp_path, out=io.StringIO())
