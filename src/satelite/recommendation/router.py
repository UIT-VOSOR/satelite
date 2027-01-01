from fastapi import APIRouter, HTTPException, Request

from satelite.recommendation.schemas import (
    ItemIn,
    PostScore,
    ScoresRequest,
    ScoresResponse,
    ViewerResult,
)
from satelite.recommendation.scoring import Candidate, Item, Viewer, score

MAX_VIEWERS = 100
MAX_CANDIDATES = 2_000

router = APIRouter(prefix="/internal/v1/recommendations")


# Hàm thường (không async) để FastAPI chạy trong threadpool, tính điểm không chặn health
@router.post("/scores")
def compute_scores(body: ScoresRequest, request: Request) -> ScoresResponse:
    if len(body.viewers) > MAX_VIEWERS or len(body.candidates) > MAX_CANDIDATES:
        raise HTTPException(
            413, f"Tối đa {MAX_VIEWERS} viewers và {MAX_CANDIDATES} candidates mỗi yêu cầu"
        )

    settings = request.app.state.settings.recommendation
    matrix = score(
        [Viewer(v.field_ids, v.description or "", _items(v.items)) for v in body.viewers],
        [Candidate(c.created_at, _items(c.items)) for c in body.candidates],
        body.computed_at,
        settings,
    )

    results = []
    for viewer, row in zip(body.viewers, matrix.tolist(), strict=True):
        excluded = set(viewer.excluded_post_ids)
        scores = [
            PostScore(post_id=candidate.post_id, score=value)
            for candidate, value in zip(body.candidates, row, strict=True)
            if value > 0 and candidate.post_id not in excluded
        ]
        results.append(ViewerResult(account_id=viewer.account_id, scores=scores))
    return ScoresResponse(
        computed_at=body.computed_at,
        algorithm_version=settings.algorithm_version,
        results=results,
    )


def _items(items: list[ItemIn]) -> list[Item]:
    return [Item(i.field_ids, i.value, i.text) for i in items]
