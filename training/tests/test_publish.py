"""publish: model card, dry run without network, token check, visibility question and confirmation."""

from __future__ import annotations

import io
import json

import pytest

from imr_training import publish
from imr_training.shared import type_names


def stand_in(tmp_path, with_eval=True):
    final = tmp_path / "models" / "run-1" / "final"
    (final / "tokenizer").mkdir(parents=True)
    for name in publish.REQUIRED:
        (final / name).write_text("{}")
    (final / "tokenizer" / "tokenizer.json").write_text("{}")
    (final.parent / "train_report.json").write_text(
        json.dumps({"train_items": 20000, "validation_items": 1100, "updates": 940})
    )
    ev = tmp_path / "eval"
    ev.mkdir()
    if with_eval:
        m = {"spearman": 0.8, "mae": 0.1, "band_accuracy": 0.6}
        t = {"accuracy": 0.85, "macro_f1": 0.8}
        (ev / "model.json").write_text(json.dumps({"n": 1200, "complexity": m, "type": t}))
        (ev / "baselines.json").write_text(
            json.dumps({"complexity": {"length_only": m}, "type": {"majority": t}})
        )
    return dict(models=tmp_path / "models", eval_dir=ev)


class FakeApi:
    def __init__(self):
        self.calls = []

    def whoami(self, token=None):
        return {"name": "someone"}

    def create_repo(self, repo_id, **kw):
        self.calls.append(("create", repo_id, kw["private"]))

    def upload_folder(self, **kw):
        self.calls.append(("upload", kw["repo_id"], kw["folder_path"]))


def test_dry_run_writes_card_and_uploads_nothing(tmp_path):
    out = io.StringIO()
    r = publish.publish(dry_run=True, out=out, ask=lambda q: pytest.fail("asked"), **stand_in(tmp_path))
    assert r == {"uploaded": False, "repo": "<your-hf-name>/intelligent-model-router-engine", "files": 6}
    text = (tmp_path / "models" / "run-1" / "final" / "README.md").read_text()
    assert text.startswith("---\nlicense: apache-2.0")
    assert all(f"`{t}`" in text for t in type_names())
    assert "| this model | 0.800 |" in text and "baseline length_only" in text
    assert "Dry run: nothing uploaded" in out.getvalue()


def test_card_without_test_results_says_so(tmp_path):
    publish.publish(dry_run=True, out=io.StringIO(), **stand_in(tmp_path, with_eval=False))
    assert "Not measured yet" in (tmp_path / "models" / "run-1" / "final" / "README.md").read_text()


def test_unfinished_model_is_refused(tmp_path):
    kw = stand_in(tmp_path)
    (kw["models"] / "run-1" / "final" / "model.safetensors").unlink()
    with pytest.raises(SystemExit, match="not a finished model"):
        publish.publish(dry_run=True, **kw)


def test_missing_token_explains_where_it_goes(tmp_path, monkeypatch):
    monkeypatch.setattr(publish, "token_from_env", lambda: None)
    with pytest.raises(SystemExit, match="HF_TOKEN"):
        publish.publish(api=FakeApi(), **stand_in(tmp_path))


def test_asks_visibility_then_confirms_then_uploads(tmp_path):
    api, answers = FakeApi(), iter(["public", "yes"])
    r = publish.publish(
        api=api, token="t", ask=lambda q: next(answers), out=io.StringIO(), **stand_in(tmp_path)
    )
    assert r["uploaded"] and r["repo"] == "someone/intelligent-model-router-engine" and r["private"] is False
    assert [c[0] for c in api.calls] == ["create", "upload"] and api.calls[0][2] is False


def test_no_upload_without_yes(tmp_path):
    api, answers = FakeApi(), iter(["", "no"])
    r = publish.publish(
        api=api, token="t", ask=lambda q: next(answers), out=io.StringIO(), **stand_in(tmp_path)
    )
    assert not r["uploaded"] and api.calls == []


def test_a_model_without_its_output_map_is_not_published(tmp_path):
    paths = stand_in(tmp_path)
    (tmp_path / "models" / "run-1" / "final" / "output_map.json").unlink()
    with pytest.raises(SystemExit, match="output_map.json"):
        publish.publish(dry_run=True, out=io.StringIO(), ask=lambda q: "", **paths)


def test_the_card_shows_users_how_to_apply_the_output_map(tmp_path):
    publish.publish(dry_run=True, out=io.StringIO(), ask=lambda q: "", **stand_in(tmp_path))
    text = (tmp_path / "models" / "run-1" / "final" / "README.md").read_text()
    assert "output_map.json" in text and "np.interp" in text and "answer_confidence" in text
