"""Lược đồ giao diện A của hợp đồng API Recommendation (mục 3.1, 3.2)."""

from typing import Annotated, Literal

from pydantic import AwareDatetime, Field

from satelite.core.schema import ApiModel

MAX_TEXT_LENGTH = 5_000


class ItemIn(ApiModel):
    id: int
    field_ids: list[int]
    # Giới hạn bigint, để số quá lớn không gây lỗi khi đổi sang số thực
    value: Annotated[int, Field(ge=0, le=2**63 - 1)] | None = None
    text: str = Field(max_length=MAX_TEXT_LENGTH)


class ViewerIn(ApiModel):
    account_id: int
    field_ids: list[int]
    description: str | None = None
    items: list[ItemIn]
    excluded_post_ids: list[int]


class CandidateIn(ApiModel):
    post_id: int
    created_at: AwareDatetime
    items: list[ItemIn]


class ScoresRequest(ApiModel):
    computed_at: AwareDatetime
    viewer_type: Literal["VOLUNTEER", "SPONSOR"]
    viewers: list[ViewerIn]
    candidates: list[CandidateIn]


class PostScore(ApiModel):
    post_id: int
    score: float


class ViewerResult(ApiModel):
    account_id: int
    scores: list[PostScore]


class ScoresResponse(ApiModel):
    computed_at: AwareDatetime
    algorithm_version: str
    results: list[ViewerResult]
