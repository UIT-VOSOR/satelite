import io
import logging

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient
from pydantic import BaseModel

from satelite.core.config import Settings
from satelite.core.logging import JsonFormatter
from satelite.main import create_app

TOKEN = "test-internal-token"
# Không có gì lắng nghe ở đây: test không cần DB sẽ không vô tình chạm vào DB dev
UNREACHABLE_DB = "postgresql://vosor_ai@127.0.0.1:1/none"
REQUEST_ID = "7d4cfb0a-3a53-4c0e-9a57-0d3f1f0f6b11"


class Item(BaseModel):
    id: int


class Payload(BaseModel):
    items: list[Item]


@pytest.fixture
def app() -> FastAPI:
    app = create_app(Settings(_env_file=None, internal_token=TOKEN, database_url=UNREACHABLE_DB))

    @app.post("/internal/v1/echo")
    async def echo(payload: Payload) -> Payload:
        return payload

    @app.get("/internal/v1/crash")
    async def crash() -> None:
        raise RuntimeError("bi-mat-trong-exception")

    return app


@pytest.fixture
def log_output(app) -> io.StringIO:
    """Nơi nhận log JSON của ứng dụng."""
    (handler,) = [h for h in logging.getLogger().handlers if isinstance(h.formatter, JsonFormatter)]
    stream = io.StringIO()
    handler.setStream(stream)
    return stream


@pytest.fixture
def anonymous(app) -> TestClient:
    return TestClient(app)


@pytest.fixture
def client(app) -> TestClient:
    return TestClient(app, headers={"X-Internal-Token": TOKEN, "X-Request-Id": REQUEST_ID})
