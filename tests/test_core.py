import json

import pytest
from pydantic import ValidationError

from satelite.core.config import Settings

from .conftest import REQUEST_ID, TOKEN


def read_logs(log_output) -> list[dict]:
    return [json.loads(line) for line in log_output.getvalue().splitlines()]


def assert_problem(response, status: int, code: str) -> dict:
    assert response.status_code == status
    assert response.headers["content-type"] == "application/problem+json"
    body = response.json()
    assert body["status"] == status
    assert body["code"] == code
    return body


def test_health_needs_no_headers(anonymous):
    response = anonymous.get("/internal/health")
    assert response.status_code == 200
    assert response.json() == {"status": "UP"}


@pytest.mark.parametrize("token", [None, "", "wrong", "sai-tiếng-việt".encode()])
def test_rejects_bad_token(anonymous, token):
    headers = {"X-Request-Id": REQUEST_ID}
    if token is not None:
        headers["X-Internal-Token"] = token
    response = anonymous.post("/internal/v1/echo", content="{not json", headers=headers)
    assert_problem(response, 401, "UNAUTHORIZED")


def test_unknown_path_requires_token(anonymous, client):
    assert_problem(anonymous.get("/internal/v1/missing"), 401, "UNAUTHORIZED")
    assert_problem(client.get("/internal/v1/missing"), 404, "NOT_FOUND")


@pytest.mark.parametrize("request_id", [None, "not-a-uuid"])
def test_requires_uuid_request_id(anonymous, request_id):
    headers = {"X-Internal-Token": TOKEN}
    if request_id is not None:
        headers["X-Request-Id"] = request_id
    response = anonymous.post("/internal/v1/echo", json={"items": []}, headers=headers)
    body = assert_problem(response, 400, "VALIDATION_FAILED")
    assert body["errors"][0]["field"] == "X-Request-Id"


def test_accepts_valid_request(client):
    response = client.post("/internal/v1/echo", json={"items": [{"id": 1}]})
    assert response.status_code == 200
    assert response.json() == {"items": [{"id": 1}]}


def test_schema_error_returns_400_without_input(client):
    response = client.post(
        "/internal/v1/echo", json={"items": [{"id": "0123456789"}, {"id": "x-y"}]}
    )
    body = assert_problem(response, 400, "VALIDATION_FAILED")
    assert body["instance"] == "/internal/v1/echo"
    assert [e["field"] for e in body["errors"]] == ["items[1].id"]
    assert "x-y" not in response.text


def test_malformed_json_returns_400(client):
    assert_problem(client.post("/internal/v1/echo", content="{not json"), 400, "VALIDATION_FAILED")


def test_wrong_method_keeps_allow_header(client):
    response = client.get("/internal/v1/echo")
    assert_problem(response, 405, "METHOD_NOT_ALLOWED")
    assert response.headers["allow"] == "POST"


def test_unexpected_error_hides_details(client, log_output):
    response = client.get("/internal/v1/crash")
    assert_problem(response, 500, "INTERNAL_ERROR")
    assert "bi-mat" not in response.text

    error, access = read_logs(log_output)
    assert error["level"] == "ERROR"
    assert error["requestId"] == REQUEST_ID
    assert error["exception"][0]["type"] == "builtins.RuntimeError"
    assert "crash" in error["exception"][0]["stack"][-1]
    assert "bi-mat" not in json.dumps(error)
    assert access["status"] == 500


def test_access_log_is_structured_and_clean(client, log_output):
    client.post("/internal/v1/echo?q=noi-dung-query", json={"items": [{"id": 987654321}]})
    (entry,) = read_logs(log_output)
    assert entry["requestId"] == REQUEST_ID
    assert (entry["method"], entry["path"]) == ("POST", "/internal/v1/echo")
    assert entry["status"] == 200
    assert entry["durationMs"] >= 0
    for secret in (TOKEN, "noi-dung-query", "987654321"):
        assert secret not in log_output.getvalue()


@pytest.mark.parametrize("value", [None, ""])
def test_settings_require_internal_token(monkeypatch, value):
    monkeypatch.delenv("INTERNAL_TOKEN", raising=False)
    if value is not None:
        monkeypatch.setenv("INTERNAL_TOKEN", value)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, database_url="x")
