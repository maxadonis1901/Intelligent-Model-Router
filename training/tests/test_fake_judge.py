"""The fake judge can be told how hard each prompt really is, so a whole run can be rehearsed for free."""

import pytest

from imr_training.labelling.judge import FakeJudge, fake_label
from imr_training.labelling.parse import parse_label
from imr_training.labelling.prompt import VERSIONS
from imr_training.labelling.smoke import spearman

IDS = [f"imr-{i:04d}" for i in range(200)]


def level(i: int) -> float:
    return (i % 50) / 49


def test_without_a_level_the_replies_are_what_they_always_were():
    assert fake_label("claude", "imr-0007", "v3") == "math_quant,84"
    assert fake_label("claude", "imr-0007", "v4") == "math_quant,1,2,1,3,1,84"
    assert fake_label("openai", "imr-0007", "v4") == "medical_health,3,4,4,4,0,14"
    assert fake_label("claude", "imr-0007", "v4r") == (
        "Fake reason for imr-0007 from claude.\nmath_quant,1,2,1,3,1,84"
    )
    assert fake_label("claude", "imr-0007", "v4", salt="again") == fake_label("claude", "imr-0007", "v4")


@pytest.mark.parametrize("version", VERSIONS)
def test_with_a_level_the_scores_follow_it(version):
    for i, pid in enumerate(IDS):
        got = parse_label(fake_label("claude", pid, version, level=level(i)), version)
        plain = parse_label(fake_label("claude", pid, version), version)
        assert got.type == plain.type  # the level says how hard a prompt is, not what it is about
        assert abs(got.overall - 100 * level(i)) <= 8.5
        if got.criteria:
            assert all(abs(c - 4 * level(i)) <= 1.5 for c in got.criteria)


def test_the_overall_score_at_a_level_is_the_same_in_every_version():
    for i, pid in enumerate(IDS[:40]):
        overall = {parse_label(fake_label("openai", pid, v, level=level(i)), v).overall for v in VERSIONS}
        assert len(overall) == 1


def test_two_judges_given_the_same_levels_agree_closely_but_not_exactly():
    a = [parse_label(fake_label("claude", p, "v4", level=level(i)), "v4").overall for i, p in enumerate(IDS)]
    b = [parse_label(fake_label("openai", p, "v4", level=level(i)), "v4").overall for i, p in enumerate(IDS)]
    assert a != b
    assert spearman(a, b) > 0.9
    plain_a = [parse_label(fake_label("claude", p, "v3"), "v3").overall for p in IDS]
    plain_b = [parse_label(fake_label("openai", p, "v3"), "v3").overall for p in IDS]
    assert abs(spearman(plain_a, plain_b)) < 0.3  # with no level the two judges are unrelated


def test_a_salt_changes_the_noise_and_nothing_else():
    first = [parse_label(fake_label("claude", p, "v4", level=level(i)), "v4") for i, p in enumerate(IDS)]
    again = [
        parse_label(fake_label("claude", p, "v4", level=level(i), salt="again"), "v4")
        for i, p in enumerate(IDS)
    ]
    assert [x.type for x in first] == [x.type for x in again]
    assert [x.overall for x in first] != [x.overall for x in again]
    assert all(abs(x.overall - y.overall) <= 16 for x, y in zip(first, again, strict=True))
    assert spearman([x.overall for x in first], [x.overall for x in again]) > 0.9


def test_a_level_outside_0_to_1_is_refused():
    with pytest.raises(ValueError, match="between 0 and 1"):
        fake_label("claude", "imr-0001", "v4", level=1.2)


def test_a_fake_judge_uses_its_signal_for_the_prompts_it_covers(tmp_path):
    judge = FakeJudge("claude", "fake-a", tmp_path, version="v4", signal={"imr-0001": 0.9}, salt="again")
    assert judge.label_one("imr-0001", "x").text == fake_label(
        "claude", "imr-0001", "v4", level=0.9, salt="again"
    )
    assert judge.label_one("imr-0002", "x").text == fake_label("claude", "imr-0002", "v4")
    batch = judge.create_batch([("imr-0001", "x")], "local-1")
    judge.batch_state(batch)
    (reply,) = judge.batch_results(batch)
    assert parse_label(reply.text, "v4").overall >= 82
