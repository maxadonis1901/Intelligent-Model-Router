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
    return dict(models=tmp_path / "models", eval_dir=ev, report=tmp_path / "no-report.md")


class FakeApi:
    def __init__(self):
        self.calls = []

    def whoami(self, token=None):
        return {"name": "someone"}

    def create_repo(self, repo_id, **kw):
        self.calls.append(("create", repo_id, kw["private"]))

    def upload_folder(self, **kw):
        self.calls.append(("upload", kw["repo_id"], kw["folder_path"], kw.get("allow_patterns")))

    def repo_exists(self, repo_id, **kw):
        return self.exists

    exists = True


def test_dry_run_writes_card_and_uploads_nothing(tmp_path):
    out = io.StringIO()
    r = publish.publish(dry_run=True, out=out, ask=lambda q: pytest.fail("asked"), **stand_in(tmp_path))
    assert r == {"uploaded": False, "repo": "<your-hf-name>/intelligent-model-router-engine", "files": 7}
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


def test_the_card_describes_the_labels_as_they_are_now(tmp_path):
    publish.publish(dry_run=True, out=io.StringIO(), **stand_in(tmp_path))
    text = (tmp_path / "models" / "run-1" / "final" / "README.md").read_text()
    assert "average of their scores" not in text and "left out of training" not in text
    assert "complexity only" in text and "33,000" in text
    assert "huggingface.co/datasets/<your-hf-name>/intelligent-model-router-dataset" in text
    assert "1,200 held-out test prompts" in text


def test_the_card_carries_the_model_report_verdicts_and_ships_the_report(tmp_path):
    report = tmp_path / "MODEL-REPORT.md"
    report.write_text(
        "# Model report\n\n**Spread: PASS.** Bands hold 18% to 23%.\n\n"
        "**Real difficulty: FAIL.** Not clearly better than prompt length.\n\nModel x.\n\n## 1. Spread\n"
    )
    publish.publish(dry_run=True, out=io.StringIO(), **{**stand_in(tmp_path), "report": report})
    final = tmp_path / "models" / "run-1" / "final"
    text = (final / "README.md").read_text()
    assert "**Spread: PASS.** Bands hold 18% to 23%." in text
    assert "**Real difficulty: FAIL.** Not clearly better than prompt length." in text
    assert "Model x." not in text and "MODEL-REPORT.md" in text
    assert (final / "MODEL-REPORT.md").read_text() == report.read_text()


def test_the_card_shows_users_how_to_apply_the_output_map(tmp_path):
    publish.publish(dry_run=True, out=io.StringIO(), ask=lambda q: "", **stand_in(tmp_path))
    text = (tmp_path / "models" / "run-1" / "final" / "README.md").read_text()
    assert "output_map.json" in text and "np.interp" in text and "answer_confidence" in text


REPORT_WITH_SECTIONS = """# Model report

**Spread: PASS.** Bands hold 18% to 23%.

## 2. Order

| scorer | rank correlation | mean error | band right |
|---|---|---|---|
| judge A against judge B | 0.893 |  |  |

## 5. Real difficulty

| benchmark | questions |
|---|---|

Routing: send every question under a threshold to the cheap model.

| sent to the cheap model | laya threshold | laya |
|---|---|---|
| 50% | 0.20 | 45.4% |

## 6. Twenty prompts to read

| # | complexity | prompt |
|---|---|---|
| 1 | 0.00 | hi |
"""


def test_the_card_leads_with_the_numbers_and_shows_examples_and_routing(tmp_path):
    report = tmp_path / "MODEL-REPORT.md"
    report.write_text(REPORT_WITH_SECTIONS)
    publish.publish(dry_run=True, out=io.StringIO(), **{**stand_in(tmp_path), "report": report})
    text = (tmp_path / "models" / "run-1" / "final" / "README.md").read_text()
    assert text.index("## At a glance") < text.index("## Use") < text.index("## Example scores")
    assert "| complexity order (rank correlation with the labels) | **0.800** | 0.800 (length_only) |" in text
    assert "agree with each other at 0.893" in text
    assert (
        "| 1 | 0.00 | hi |" in text
        and "### Routing on real outcomes" in text
        and "| 50% | 0.20 | 45.4% |" in text
    )
    assert "| sent to the cheap model | this model threshold | this model |" in text
    assert "| benchmark | questions |" not in text  # only the routing part of section 5
    assert "pip install laya==0.5.4" in text


def test_the_card_opens_with_a_centered_header_badges_and_links(tmp_path):
    report = tmp_path / "MODEL-REPORT.md"
    report.write_text(REPORT_WITH_SECTIONS)
    publish.publish(dry_run=True, out=io.StringIO(), **{**stand_in(tmp_path), "report": report})
    text = (tmp_path / "models" / "run-1" / "final" / "README.md").read_text()
    top = text[: text.index("## What it does")]
    assert '<h1 align="center">IMR-MODEL</h1>' in top and "Intelligent Model Router (imr)" in top
    banner = (
        "https://huggingface.co/<your-hf-name>/intelligent-model-router-engine/resolve/main/assets/banner.svg"
    )
    assert top.index(banner) < top.index("<h1")
    assert top.count("https://img.shields.io/badge/") == 4 and "Apache--2.0" in top
    assert top.count('style="display: inline-block; vertical-align: middle;"') == 4  # one row on HF
    assert publish.WEBSITE in top and "pypi.org/project/intelligent-model-router/" in top
    assert "<h3>0.800</h3>" in top and "<h3>85.0%</h3>" in top and "agree with each other at 0.893" in top
    assert (
        "pip install intelligent-model-router" in text
        and "from intelligent_model_router import Router" in text
    )
    assert text.count("<details>") == text.count("</details>") == 2
    assert "raw.githubusercontent" not in text and "<script" not in text and "<style" not in text
    assert text.rstrip().endswith("</div>") and "Made with ❤️ by **[Sherwin Vishesh Jathanna]" in text


def test_the_banner_ships_next_to_the_card(tmp_path):
    publish.publish(dry_run=True, out=io.StringIO(), **stand_in(tmp_path))
    shipped = tmp_path / "models" / "run-1" / "final" / "assets" / "banner.svg"
    assert shipped.read_bytes() == publish.BANNER.read_bytes()


def test_the_card_front_matter_is_valid_yaml(tmp_path):
    yaml = pytest.importorskip("yaml")
    publish.publish(dry_run=True, out=io.StringIO(), **stand_in(tmp_path))
    text = (tmp_path / "models" / "run-1" / "final" / "README.md").read_text()
    meta = yaml.safe_load(text.split("---\n")[1])
    assert meta["license"] == "apache-2.0" and meta["library_name"] == "laya"
    assert meta["base_model"] == "convaiinnovations/laya" and "router" in meta["tags"]


def test_the_card_without_test_results_has_no_headline_figures(tmp_path):
    publish.publish(dry_run=True, out=io.StringIO(), **stand_in(tmp_path, with_eval=False))
    text = (tmp_path / "models" / "run-1" / "final" / "README.md").read_text()
    assert "<h1 align=" in text and "<table>" not in text


def test_card_only_uploads_the_card_and_its_banner_and_nothing_else(tmp_path):
    api, out = FakeApi(), io.StringIO()
    r = publish.publish(
        card_only=True, api=api, token="t", ask=lambda q: "yes", out=out, **stand_in(tmp_path)
    )
    final = tmp_path / "models" / "run-1" / "final"
    readme = final / "README.md"
    assert r == {"uploaded": True, "repo": "someone/intelligent-model-router-engine", "files": 2}
    assert api.calls == [
        ("upload", "someone/intelligent-model-router-engine", str(final), ["README.md", "assets/banner.svg"])
    ]
    assert readme.read_text().startswith("---\nlicense: apache-2.0")
    assert "Nothing else was uploaded" in out.getvalue()


def test_card_only_needs_no_weights_and_never_asks_about_visibility(tmp_path):
    kw = stand_in(tmp_path)
    for name in publish.REQUIRED:
        (kw["models"] / "run-1" / "final" / name).unlink()
    asked = []
    publish.publish(
        card_only=True,
        api=FakeApi(),
        token="t",
        ask=lambda q: asked.append(q) or "yes",
        out=io.StringIO(),
        **kw,
    )
    assert len(asked) == 1 and "private" not in asked[0].lower() and "README.md" in asked[0]


def test_card_only_without_yes_uploads_nothing(tmp_path):
    api = FakeApi()
    r = publish.publish(
        card_only=True, api=api, token="t", ask=lambda q: "no", out=io.StringIO(), **stand_in(tmp_path)
    )
    assert not r["uploaded"] and api.calls == []


def test_card_only_refuses_a_repo_that_is_not_there_yet(tmp_path):
    api = FakeApi()
    api.exists = False
    with pytest.raises(SystemExit, match="without --card-only"):
        publish.publish(
            card_only=True, api=api, token="t", ask=lambda q: "yes", out=io.StringIO(), **stand_in(tmp_path)
        )
    assert api.calls == []


def test_card_only_dry_run_writes_the_card_and_uploads_nothing(tmp_path):
    out = io.StringIO()
    r = publish.publish(
        card_only=True, dry_run=True, out=out, ask=lambda q: pytest.fail("asked"), **stand_in(tmp_path)
    )
    assert not r["uploaded"] and "Dry run: nothing uploaded" in out.getvalue()


def test_the_card_shows_what_routing_saves_the_files_and_a_citation(tmp_path):
    report = tmp_path / "MODEL-REPORT.md"
    report.write_text(REPORT_WITH_SECTIONS)
    publish.publish(dry_run=True, out=io.StringIO(), **{**stand_in(tmp_path), "report": report})
    text = (tmp_path / "models" / "run-1" / "final" / "README.md").read_text()
    assert f'<a href="{publish.DOCS}">Docs</a>' in text[: text.index("## What it does")]
    assert "| `balanced` (the default) | Haiku 20%, Sonnet 40%, Opus 30%, Fable 10% | 71% |" in text
    assert "| `max-savings` | Haiku 60%, Sonnet 35%, Opus 5% | 24% |" in text
    assert all(f"| `{name}` |" in text for name, _ in publish.REPO_FILES)
    assert f"[website]({publish.DOCS}MODEL-REPORT.html)" in text
    assert "@software{imr_model_2026," in text and "huggingface.co/<your-hf-name>/" in text
    assert text.index("## Citation") < text.index('<div align="center">\n<br>')


def test_the_profile_table_matches_the_library():
    app = pytest.importorskip("intelligent_model_router.ui.app")
    cards = {c["name"]: c for c in json.loads(app._builtin_cards())}
    names = {"haiku": "Haiku", "sonnet": "Sonnet", "opus": "Opus", "fable": "Fable"}
    assert [p[0] for p in publish.PROFILES] == ["balanced", "save-money", "max-savings", "best-quality"]
    assert set(cards) == {p[0] for p in publish.PROFILES}
    for name, _, spread, cost in publish.PROFILES:
        tiers = ", ".join(f"{names[t['model']]} {t['share']:.0%}" for t in cards[name]["tiers"])
        assert spread == tiers
        shown = float(cost.rstrip("%"))
        assert abs(shown - cards[name]["cost"] * 100) < 0.5, (name, cards[name]["cost"])
