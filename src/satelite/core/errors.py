"""Lỗi trả về dạng `application/problem+json`, cùng cấu trúc với Backend (RFC 9457)."""

import logging
from collections.abc import Mapping, Sequence
from http import HTTPStatus

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from psycopg import OperationalError
from starlette.exceptions import HTTPException

logger = logging.getLogger(__name__)


class ProblemResponse(JSONResponse):
    media_type = "application/problem+json"


def problem(
    status: int,
    detail: str,
    instance: str,
    *,
    code: str | None = None,
    errors: list[dict[str, str]] | None = None,
    headers: Mapping[str, str] | None = None,
) -> ProblemResponse:
    http_status = HTTPStatus(status)
    body = {
        "type": "about:blank",
        "title": http_status.phrase,
        "status": status,
        "detail": detail,
        "instance": instance,
        "code": code or http_status.name,
    }
    if errors is not None:
        body["errors"] = errors
    return ProblemResponse(body, status_code=status, headers=headers)


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(RequestValidationError, _handle_validation)
    app.add_exception_handler(HTTPException, _handle_http)
    app.add_exception_handler(OperationalError, _handle_database)


async def _handle_validation(request: Request, exc: RequestValidationError) -> ProblemResponse:
    # Hợp đồng yêu cầu 400 thay cho 422 mặc định. Không trả `input` vì có thể chứa dữ liệu nhạy cảm.
    errors = [{"field": _field_path(e["loc"]), "message": e["msg"]} for e in exc.errors()]
    return problem(
        400, "Dữ liệu không hợp lệ", request.url.path, code="VALIDATION_FAILED", errors=errors
    )


async def _handle_http(request: Request, exc: HTTPException) -> ProblemResponse:
    return problem(exc.status_code, str(exc.detail), request.url.path, headers=exc.headers)


async def _handle_database(request: Request, exc: OperationalError) -> ProblemResponse:
    """Mất kết nối hoặc hết kết nối trong pool."""
    logger.error("Không truy cập được cơ sở dữ liệu", exc_info=exc)
    return problem(503, "Dịch vụ tạm thời không khả dụng, vui lòng thử lại sau", request.url.path)


def _field_path(loc: Sequence[str | int]) -> str:
    """("body", "viewers", 0, "accountId") -> "viewers[0].accountId"."""
    path = ""
    for part in loc[1:]:
        if isinstance(part, int):
            path += f"[{part}]"
        else:
            path += f".{part}" if path else part
    return path
