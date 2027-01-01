import copy

import pytest

from satelite.core import middleware

from .test_core import assert_problem

URL = "/internal/v1/recommendations/scores"

# Ví dụ trong hợp đồng, mục 3.1
EXAMPLE = {
    "computedAt": "2026-12-30T17:00:00Z",
    "viewerType": "SPONSOR",
    "viewers": [
        {
            "accountId": 12,
            "fieldIds": [1, 4],
            "description": "Công ty nước giải khát ...",
            "items": [
                {
                    "id": 31,
                    "fieldIds": [4],
                    "value": 20000000,
                    "text": "Mô tả và quyền lợi mong muốn ...",
                }
            ],
            "excludedPostIds": [90],
        }
    ],
    "candidates": [
        {
            "postId": 88,
            "createdAt": "2026-12-01T08:00:00Z",
            "items": [
                {
                    "id": 57,
                    "fieldIds": [4],
                    "value": 25000000,
                    "text": "Mô tả và quyền lợi cung cấp ...",
                }
            ],
        }
    ],
}


@pytest.fixture
def body() -> dict:
    return copy.deepcopy(EXAMPLE)


def test_contract_example(client, body):
    response = client.post(URL, json=body)
    assert response.status_code == 200
    result = response.json()
    (viewer,) = result.pop("results")
    assert result == {"computedAt": "2026-12-30T17:00:00Z", "algorithmVersion": "content-1"}
    assert viewer["accountId"] == 12
    (entry,) = viewer["scores"]
    assert entry.keys() == {"postId", "score"}
    assert entry["postId"] == 88
    # F = 1, B = 0,8, R = 0,5^(29,375/30), cộng phần T trong khoảng (0; 0,2)
    without_text = 0.40 + 0.25 * 0.8 + 0.15 * 0.5 ** (29.375 / 30)
    assert without_text < entry["score"] < without_text + 0.2
    assert entry["score"] == round(entry["score"], 4)


def test_skips_excluded_and_zero_scores_but_keeps_every_viewer(client, body):
    post = body["candidates"][0]
    body["candidates"] = [
        post,
        post | {"postId": 90},
        # Không khớp gì và đã quá cũ: điểm làm tròn về 0
        {
            "postId": 91,
            "createdAt": "2020-01-01T00:00:00Z",
            "items": [{"id": 1, "fieldIds": [], "value": None, "text": ""}],
        },
    ]
    viewer = body["viewers"][0]
    body["viewers"] = [
        viewer,
        viewer | {"accountId": 13, "excludedPostIds": [88, 90]},
        viewer | {"accountId": 14, "excludedPostIds": []},
    ]
    results = client.post(URL, json=body).json()["results"]
    assert [(r["accountId"], [s["postId"] for s in r["scores"]]) for r in results] == [
        (12, [88]),
        (13, []),
        (14, [88, 90]),
    ]


def test_accepts_null_or_missing_optional_fields(client, body):
    body["viewers"][0] |= {"description": None, "items": []}
    body["candidates"][0]["items"][0]["value"] = None
    assert client.post(URL, json=body).status_code == 200
    del body["viewers"][0]["description"]
    del body["candidates"][0]["items"][0]["value"]
    assert client.post(URL, json=body).status_code == 200


def test_empty_lists(client, body):
    response = client.post(URL, json=body | {"candidates": []})
    assert response.json()["results"] == [{"accountId": 12, "scores": []}]
    assert client.post(URL, json=body | {"viewers": []}).json()["results"] == []


@pytest.mark.parametrize(
    ("change", "field"),
    [
        (lambda b: b.pop("computedAt"), "computedAt"),
        (lambda b: b.update(computedAt="2026-12-30T17:00:00"), "computedAt"),
        (lambda b: b.update(viewerType="ADMIN"), "viewerType"),
        (lambda b: b["viewers"][0].pop("accountId"), "viewers[0].accountId"),
        (lambda b: b["viewers"][0]["items"][0].update(value=-1), "viewers[0].items[0].value"),
        (lambda b: b["viewers"][0]["items"][0].update(value=10**400), "viewers[0].items[0].value"),
        (lambda b: b["candidates"][0]["items"][0].pop("text"), "candidates[0].items[0].text"),
        (
            lambda b: b["candidates"][0]["items"][0].update(text="a" * 5001),
            "candidates[0].items[0].text",
        ),
    ],
)
def test_invalid_schema_returns_400(client, body, change, field):
    change(body)
    problem = assert_problem(client.post(URL, json=body), 400, "VALIDATION_FAILED")
    assert [e["field"] for e in problem["errors"]] == [field]


@pytest.mark.parametrize(("key", "limit"), [("viewers", 100), ("candidates", 2000)])
def test_batch_limits(client, body, key, limit):
    body[key] *= limit
    assert client.post(URL, json=body).status_code == 200
    body[key].append(body[key][0])
    assert_problem(client.post(URL, json=body), 413, "CONTENT_TOO_LARGE")


def test_body_size_limit(client, monkeypatch):
    monkeypatch.setattr(middleware, "MAX_BODY_BYTES", 1000)
    assert_problem(client.post(URL, content=b" " * 1001), 413, "CONTENT_TOO_LARGE")
    # Chunked: không có Content-Length
    chunks = (b" " * 400 for _ in range(3))
    assert_problem(client.post(URL, content=chunks), 413, "CONTENT_TOO_LARGE")
    assert_problem(client.post(URL, content=b" " * 1000), 400, "VALIDATION_FAILED")


def test_requires_token(anonymous, body):
    assert_problem(anonymous.post(URL, json=body), 401, "UNAUTHORIZED")
