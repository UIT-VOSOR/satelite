"""Thuật toán `content-1` (hợp đồng API Recommendation, mục 3.3).

score = wF·F + wB·B + wT·T + wR·R, chấm từng cặp item và lấy điểm cao nhất cho bài.
"""

import unicodedata
from collections.abc import Collection, Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np
from scipy.sparse import csr_matrix
from sklearn.feature_extraction.text import CountVectorizer, TfidfTransformer

from satelite.core.config import RecommendationSettings


@dataclass(frozen=True, slots=True)
class Item:
    """Một Proposal hoặc Package."""

    field_ids: Collection[int]
    value: int | None
    text: str


@dataclass(frozen=True, slots=True)
class Viewer:
    """Tổ chức cần gợi ý. `items` rỗng thì chấm theo hồ sơ (`field_ids`, `description`)."""

    field_ids: Collection[int]
    description: str
    items: Sequence[Item]


@dataclass(frozen=True, slots=True)
class Candidate:
    """Bài đăng. Bài không có item thì không có cặp nào để chấm, điểm bằng 0."""

    created_at: datetime
    items: Sequence[Item]


def score(
    viewers: Sequence[Viewer],
    candidates: Sequence[Candidate],
    computed_at: datetime,
    settings: RecommendationSettings,
) -> np.ndarray:
    """Ma trận điểm (viewers x candidates), từ 0 đến 1, bốn chữ số thập phân.

    Các mốc thời gian phải có múi giờ.
    """
    scores = np.zeros((len(viewers), len(candidates)))
    # Chỉ giữ bài có item: reduceat bên dưới không xử lý được nhóm rỗng
    scorable = [i for i, c in enumerate(candidates) if c.items]
    if not viewers or not scorable:
        return scores

    items = [item for i in scorable for item in candidates[i].items]
    counts = [len(candidates[i].items) for i in scorable]
    first_item = np.cumsum([0, *counts[:-1]])

    # Tổ chức chưa có Proposal hoặc Package Open được chấm như một item lấy từ hồ sơ
    owned = [v.items or [Item(v.field_ids, None, v.description)] for v in viewers]
    vectors = _tfidf(
        [
            *(item.text for own in owned for item in own),
            *(item.text for item in items),
            # Chỉ góp vào IDF: mô tả của tổ chức đã có item
            *(v.description for v in viewers if v.items),
        ]
    )
    own_total = sum(map(len, owned))
    fields = _FieldIndex(items)
    values = _values(items)
    texts = vectors[own_total : own_total + len(items)].T.tocsr()
    recency = settings.recency_weight * _recency(
        [candidates[i].created_at for i in scorable], computed_at, settings.recency_half_life_days
    )

    # Tính theo từng tổ chức để bộ nhớ không tăng theo số tổ chức trong lô
    start = 0
    for row, own in enumerate(owned):
        pairs = settings.field_weight * fields.jaccard(own)
        pairs += settings.budget_weight * _value_ratio(_values(own), values)
        # Vector TF-IDF đã chuẩn hóa L2 nên tích vô hướng chính là cosine
        pairs += settings.text_weight * (vectors[start : start + len(own)] @ texts).toarray()
        start += len(own)
        best = np.maximum.reduceat(pairs.max(axis=0), first_item)
        scores[row, scorable] = best + recency

    # Sai số dấu phẩy động có thể làm tổng nhỉnh hơn 1
    return np.clip(scores, 0, 1).round(4)


class _FieldIndex:
    """F: Jaccard giữa lĩnh vực của các item với lĩnh vực của mọi item ứng viên."""

    def __init__(self, items: Sequence[Item]) -> None:
        known = sorted({f for item in items for f in item.field_ids})
        self._column = {f: i for i, f in enumerate(known)}
        self._matrix = self._encode(items)
        self._sizes = self._matrix.sum(axis=1)

    def _encode(self, items: Sequence[Item]) -> np.ndarray:
        matrix = np.zeros((len(items), len(self._column)))
        for row, item in enumerate(items):
            matrix[row, [self._column[f] for f in item.field_ids if f in self._column]] = 1
        return matrix

    def jaccard(self, items: Sequence[Item]) -> np.ndarray:
        shared = self._encode(items) @ self._matrix.T
        # Kích thước lấy từ dữ liệu gốc, vì có thể có lĩnh vực không ứng viên nào dùng
        sizes = np.array([len(set(item.field_ids)) for item in items])
        union = sizes[:, None] + self._sizes - shared
        return np.divide(shared, union, out=np.zeros_like(shared), where=union > 0)


def _values(items: Sequence[Item]) -> np.ndarray:
    return np.array([item.value or 0 for item in items], dtype=float)


def _value_ratio(own: np.ndarray, others: np.ndarray) -> np.ndarray:
    """B: giá trị nhỏ chia giá trị lớn; thiếu một bên thì bằng 0."""
    low = np.minimum(own[:, None], others)
    high = np.maximum(own[:, None], others)
    return np.divide(low, high, out=np.zeros_like(low), where=low > 0)


def _recency(created: Sequence[datetime], computed_at: datetime, half_life: float) -> np.ndarray:
    """R: giảm một nửa sau mỗi chu kỳ. Bài tạo sau `computed_at` coi như vừa tạo."""
    days = np.array([(computed_at - c) / timedelta(days=1) for c in created])
    return 0.5 ** (np.maximum(days, 0) / half_life)


def _tfidf(texts: Sequence[str]) -> csr_matrix:
    """Vector TF-IDF của từng văn bản. IDF chỉ đếm các văn bản có từ."""
    # Mẫu mặc định bỏ từ một ký tự, trong khi tiếng Việt có những từ như "y", "ở"
    vectorizer = CountVectorizer(preprocessor=_normalize, token_pattern=r"\b\w+\b")
    try:
        counts = vectorizer.fit_transform(texts)
    except ValueError:  # Không văn bản nào có từ
        return csr_matrix((len(texts), 1))
    return TfidfTransformer().fit(counts[counts.getnnz(axis=1) > 0]).transform(counts)


def _normalize(text: str) -> str:
    # Chuỗi dạng NFD tách dấu thành ký tự riêng, làm "tài" bị cắt thành nhiều từ
    return unicodedata.normalize("NFC", text).lower()
