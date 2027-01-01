import logging
import secrets
import time
from uuid import UUID

from fastapi import HTTPException
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from satelite.core.errors import ProblemResponse, problem
from satelite.core.health import HEALTH_PATH
from satelite.core.logging import request_id_var

logger = logging.getLogger(__name__)

MAX_BODY_BYTES = 20 * 1024 * 1024


class RequestMiddleware:
    """Xác thực nội bộ, giới hạn body, gắn `X-Request-Id` vào log, chặn lỗi không lường trước.

    Làm ở middleware thay vì dependency để từ chối trước khi đọc body, và để route mới mặc định
    được bảo vệ. Chỉ health được miễn.
    """

    def __init__(self, app: ASGIApp, internal_token: str) -> None:
        self.app = app
        self._token = internal_token.encode()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        path = scope["path"]
        headers = Headers(scope=scope)
        request_id = _parse_uuid(headers.get("x-request-id"))
        status: int | None = None
        received = 0

        async def send_tracked(message: Message) -> None:
            nonlocal status
            if message["type"] == "http.response.start":
                status = message["status"]
            await send(message)

        async def receive_limited() -> Message:
            """Chặn body quá lớn. Đếm byte thực nhận vì body chunked không có Content-Length."""
            nonlocal received
            message = await receive()
            received += len(message.get("body", b""))
            if received > MAX_BODY_BYTES:
                # Đọc bỏ phần còn lại: trả lời khi client đang gửi thì kết nối bị ngắt,
                # Backend thấy lỗi mạng thay vì 413
                while message.get("more_body", False):
                    message = await receive()
                # FastAPI chỉ giữ nguyên mã lỗi khi exception lúc đọc body là HTTPException
                raise HTTPException(413, "Body vượt quá 20 MB")
            return message

        context = request_id_var.set(request_id)
        started = time.perf_counter()
        try:
            rejection = None if path == HEALTH_PATH else self._reject(headers, request_id, path)
            await (rejection or self.app)(scope, receive_limited, send_tracked)
        except Exception:
            logger.exception("Lỗi không xử lý được")
            if status is not None:
                raise  # Đã gửi một phần phản hồi, để server đóng kết nối
            response = problem(
                500, "Đã có lỗi xảy ra, vui lòng thử lại sau", path, code="INTERNAL_ERROR"
            )
            await response(scope, receive, send_tracked)
        finally:
            logger.log(
                logging.DEBUG if path == HEALTH_PATH else logging.INFO,
                "Xử lý yêu cầu",
                extra={
                    "fields": {
                        "method": scope["method"],
                        "path": path,
                        "status": status,
                        "durationMs": round((time.perf_counter() - started) * 1000, 1),
                    }
                },
            )
            request_id_var.reset(context)

    def _reject(
        self, headers: Headers, request_id: str | None, path: str
    ) -> ProblemResponse | None:
        token = headers.get("x-internal-token", "").encode("latin-1")
        if not secrets.compare_digest(token, self._token):
            return problem(401, "X-Internal-Token thiếu hoặc không đúng", path)
        if request_id is None:
            return problem(
                400,
                "Dữ liệu không hợp lệ",
                path,
                code="VALIDATION_FAILED",
                errors=[{"field": "X-Request-Id", "message": "Bắt buộc, phải là UUID"}],
            )
        return None


def _parse_uuid(value: str | None) -> str | None:
    try:
        return str(UUID(value)) if value else None
    except ValueError:
        return None
