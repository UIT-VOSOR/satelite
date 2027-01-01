import math
import random
import re
import unicodedata
from collections import Counter
from datetime import UTC, datetime, timedelta

import numpy as np
import pytest
from pydantic import ValidationError

from satelite.core.config import RecommendationSettings, Settings
from satelite.recommendation.scoring import Candidate, Item, Viewer, score

NOW = datetime(2026, 12, 30, 17, tzinfo=UTC)
DEFAULT = RecommendationSettings()


def only(component: str) -> RecommendationSettings:
    """Cấu hình chỉ bật một thành phần, để kiểm tra riêng F, B, T hoặc R."""
    weights = dict.fromkeys(("field", "budget", "text", "recency"), 0.0) | {component: 1.0}
    return RecommendationSettings(
        algorithm_version="test", **{f"{name}_weight": w for name, w in weights.items()}
    )


def score_pair(own: Item, other: Item, component: str) -> float:
    viewer = Viewer(field_ids=[], description="", items=[own])
    return score([viewer], [Candidate(NOW, [other])], NOW, only(component))[0, 0]


@pytest.mark.parametrize(
    ("own", "other", "expected"),
    [
        ([1, 4], [4], 0.5),
        ([1, 2], [2, 3], 0.3333),
        ([4, 4], [4], 1),
        ([1], [2], 0),
        ([], [], 0),
        ([], [1], 0),
    ],
)
def test_field_is_jaccard(own, other, expected):
    assert score_pair(Item(own, None, ""), Item(other, None, ""), "field") == expected


@pytest.mark.parametrize(
    ("own", "other", "expected"),
    [
        (20_000_000, 25_000_000, 0.8),
        (25_000_000, 20_000_000, 0.8),
        (5, 5, 1),
        (None, 5, 0),
        (5, None, 0),
        (None, None, 0),
        (0, 0, 0),
    ],
)
def test_budget_is_value_ratio(own, other, expected):
    assert score_pair(Item([], own, ""), Item([], other, ""), "budget") == expected


def test_text_is_tfidf_cosine():
    def text_score(a, b):
        return score_pair(Item([], None, a), Item([], None, b), "text")

    assert text_score("tài trợ sự kiện", "Tài Trợ sự kiện") == 1
    assert text_score("tài trợ", "âm nhạc") == 0
    assert text_score("", "") == 0
    assert text_score("...", "!!!") == 0
    # Tính tay: idf(a) = 1, idf(b) = idf(c) = ln(3/2) + 1
    idf = math.log(3 / 2) + 1
    assert text_score("a b", "a c") == pytest.approx(1 / (1 + idf**2), abs=5e-5)


def test_text_ignores_unicode_form():
    nfc = "tài trợ chương trình"
    nfd = unicodedata.normalize("NFD", nfc)
    assert nfc != nfd
    assert score_pair(Item([], None, nfc), Item([], None, nfd), "text") == 1


@pytest.mark.parametrize(
    ("age", "expected"),
    [
        (timedelta(0), 1),
        (timedelta(days=30), 0.5),
        (timedelta(days=60), 0.25),
        (timedelta(days=15), 0.7071),
        (timedelta(hours=12), 0.9885),
        (timedelta(days=-3), 1),
    ],
)
def test_recency_halves_every_30_days(age, expected):
    viewer = Viewer([], "", [])
    candidate = Candidate(NOW - age, [Item([], None, "")])
    assert score([viewer], [candidate], NOW, only("recency"))[0, 0] == expected


def test_weighted_sum():
    viewer = Viewer([], "", [Item([1, 4], 20_000_000, "tài trợ")])
    candidate = Candidate(NOW - timedelta(days=30), [Item([4], 25_000_000, "tài trợ")])
    # 0,40·0,5 + 0,25·0,8 + 0,20·1 + 0,15·0,5
    assert score([viewer], [candidate], NOW, DEFAULT)[0, 0] == 0.675


def test_perfect_match_scores_one():
    item = Item([1], 10, "tài trợ sự kiện âm nhạc")
    assert score([Viewer([], "", [item])], [Candidate(NOW, [item])], NOW, DEFAULT)[0, 0] == 1


def test_takes_best_pair_not_best_of_each_component():
    viewer = Viewer([], "", [Item([1], 100, "")])
    # Một item khớp lĩnh vực, một item khớp giá trị: không được cộng gộp hai item
    candidate = Candidate(NOW, [Item([1], None, ""), Item([2], 100, "")])
    assert score([viewer], [candidate], NOW, DEFAULT)[0, 0] == 0.55


def test_viewer_without_items_uses_profile():
    viewer = Viewer([4], "nước giải khát", [])
    candidate = Candidate(NOW, [Item([4], 10, "nước giải khát")])
    # B = 0: 0,40 + 0,20 + 0,15
    assert score([viewer], [candidate], NOW, DEFAULT)[0, 0] == 0.75


def test_viewer_with_items_ignores_profile():
    viewer = Viewer([4], "nước giải khát", [Item([1], None, "")])
    candidate = Candidate(NOW, [Item([4], 10, "nước giải khát")])
    assert score([viewer], [candidate], NOW, DEFAULT)[0, 0] == 0.15


def test_empty_inputs():
    viewer = Viewer([1], "a", [])
    filled = Candidate(NOW, [Item([1], 1, "a")])
    assert score([], [filled], NOW, DEFAULT).shape == (0, 1)
    assert score([viewer], [], NOW, DEFAULT).shape == (1, 0)
    empty = Candidate(NOW, [])
    result = score([viewer], [empty, filled, empty], NOW, DEFAULT)
    assert result[0, 0] == result[0, 2] == 0
    assert result[0, 1] > 0


def naive_score(viewers, candidates, computed_at) -> list[list[float]]:
    """Bản cài đặt trực tiếp theo công thức trong hợp đồng, không vector hóa."""

    def words(text):
        return re.findall(r"\w+", text.lower())

    corpus = [v.description for v in viewers]
    corpus += [i.text for owner in (*viewers, *candidates) for i in owner.items]
    corpus = [set(words(t)) for t in corpus if t]
    frequency = Counter(w for doc in corpus for w in doc)

    def vector(text):
        raw = {
            w: n * (math.log((1 + len(corpus)) / (1 + frequency[w])) + 1)
            for w, n in Counter(words(text)).items()
        }
        norm = math.sqrt(sum(x * x for x in raw.values()))
        return {w: x / norm for w, x in raw.items()}

    def pair(a, b):
        fa, fb = set(a.field_ids), set(b.field_ids)
        f = len(fa & fb) / len(fa | fb) if fa | fb else 0
        v = min(a.value, b.value) / max(a.value, b.value) if a.value and b.value else 0
        ta, tb = vector(a.text), vector(b.text)
        t = sum(x * tb.get(w, 0) for w, x in ta.items())
        return 0.40 * f + 0.25 * v + 0.20 * t

    result = []
    for viewer in viewers:
        own = viewer.items or [Item(viewer.field_ids, None, viewer.description)]
        row = []
        for candidate in candidates:
            days = (computed_at - candidate.created_at).total_seconds() / 86400
            best = max((pair(a, b) for a in own for b in candidate.items), default=None)
            row.append(0 if best is None else best + 0.15 * 0.5 ** (days / 30))
        result.append(row)
    return result


def test_matches_naive_implementation():
    rng = random.Random(6)
    vocabulary = "tài trợ sự kiện âm nhạc thể thao sinh viên công nghệ y ở nước".split()

    def item():
        return Item(
            rng.sample(range(8), rng.randint(0, 4)),
            rng.choice([None, rng.randint(1, 200) * 1_000_000]),
            " ".join(rng.choices(vocabulary, k=rng.randint(0, 12))),
        )

    def items():
        return [item() for _ in range(rng.randint(0, 4))]

    viewers = [Viewer([rng.randrange(8)], item().text, items()) for _ in range(15)]
    candidates = [
        Candidate(NOW - timedelta(hours=rng.randint(0, 5000)), items()) for _ in range(40)
    ]
    expected = naive_score(viewers, candidates, NOW)
    actual = score(viewers, candidates, NOW, DEFAULT)
    np.testing.assert_allclose(actual, expected, atol=5.1e-5)


def test_settings_from_environment(monkeypatch):
    monkeypatch.setenv("RECOMMENDATION__ALGORITHM_VERSION", "content-2")
    monkeypatch.setenv("RECOMMENDATION__FIELD_WEIGHT", "0.5")
    monkeypatch.setenv("RECOMMENDATION__BUDGET_WEIGHT", "0.15")
    settings = Settings(_env_file=None, internal_token="x", database_url="x").recommendation
    assert settings.algorithm_version == "content-2"
    assert (settings.field_weight, settings.budget_weight, settings.text_weight) == (0.5, 0.15, 0.2)


@pytest.mark.parametrize(
    "overrides",
    [
        {"algorithm_version": "x", "field_weight": 0.9},
        {"algorithm_version": "x", "field_weight": -0.1, "budget_weight": 0.75},
        {"algorithm_version": "x", "recency_half_life_days": 0},
        # Đổi tham số nhưng quên đổi phiên bản
        {"field_weight": 0.5, "budget_weight": 0.15},
        {"recency_half_life_days": 15},
    ],
)
def test_settings_reject_invalid_parameters(overrides):
    with pytest.raises(ValidationError):
        RecommendationSettings(**overrides)
