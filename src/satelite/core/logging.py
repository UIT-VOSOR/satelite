import json
import logging
import sys
import traceback
from contextvars import ContextVar
from datetime import UTC, datetime

request_id_var: ContextVar[str | None] = ContextVar("request_id", default=None)


class JsonFormatter(logging.Formatter):
    """Mỗi bản ghi là một dòng JSON.

    Dữ liệu bổ sung truyền qua `extra={"fields": {...}}`. Với exception chỉ ghi loại và vị trí,
    không ghi thông điệp, vì thông điệp có thể chứa dữ liệu người dùng (ví dụ lỗi của Pydantic).
    """

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "timestamp": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "requestId": request_id_var.get(),
            **getattr(record, "fields", {}),
        }
        if record.exc_info and record.exc_info[1]:
            entry["exception"] = _describe_exception(record.exc_info[1])
        return json.dumps(entry, ensure_ascii=False, default=str)


def _describe_exception(exc: BaseException) -> list[dict]:
    """Chuỗi exception, từ lỗi ngoài cùng đến nguyên nhân gốc."""
    chain = []
    seen = set()
    current: BaseException | None = exc
    while current is not None and id(current) not in seen:
        seen.add(id(current))
        frames = traceback.extract_tb(current.__traceback__)
        chain.append(
            {
                "type": f"{type(current).__module__}.{type(current).__qualname__}",
                "stack": [f"{f.filename}:{f.lineno} {f.name}" for f in frames],
            }
        )
        current = current.__cause__ or current.__context__
    return chain


def configure_logging(level: str) -> None:
    if hasattr(sys.stdout, "reconfigure"):
        # Trên Windows, stdout chuyển hướng ra file không mặc định là UTF-8
        sys.stdout.reconfigure(encoding="utf-8")
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(level)

    # Uvicorn tự gắn handler riêng: gỡ ra để log của nó cũng theo định dạng chung
    for name in ("uvicorn", "uvicorn.error"):
        logger = logging.getLogger(name)
        logger.handlers = []
        logger.propagate = True
    # RequestMiddleware đã ghi log truy cập kèm requestId; log của uvicorn còn chứa query string
    logging.getLogger("uvicorn.access").disabled = True
    # HTTP client ghi nguyên URL ở mức INFO, có thể chứa chữ ký hoặc tham số nhạy cảm
    for name in ("httpx", "httpx2"):
        logging.getLogger(name).setLevel(logging.WARNING)
