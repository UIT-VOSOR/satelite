# syntax=docker/dockerfile:1

# ---- Stage 1: cài dependency và ứng dụng vào /app/.venv bằng uv ----
# Giữ phiên bản uv khớp với UV_VERSION trong .github/workflows/ci.yml
FROM ghcr.io/astral-sh/uv:0.14.0-python3.14-trixie-slim AS build
WORKDIR /app
ENV UV_COMPILE_BYTECODE=1 \
    UV_LINK_MODE=copy \
    UV_PYTHON_DOWNLOADS=never

# Dependency ít thay đổi: cài trước để tận dụng cache layer khi chỉ đổi mã nguồn
COPY pyproject.toml uv.lock ./
RUN uv sync --locked --no-dev --no-install-project

COPY README.md ./
COPY src src
RUN uv sync --locked --no-dev --no-editable

# ---- Stage 2: runtime chỉ có Python và môi trường đã cài ----
FROM python:3.14-slim-trixie
WORKDIR /app

RUN useradd --system --no-create-home vosor

COPY --from=build /app/.venv .venv
# Alembic chạy từ chính image này trước mỗi lần triển khai (preDeployCommand trong railway.json)
COPY pyproject.toml ./
COPY migrations migrations

ENV PATH="/app/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    TZ=UTC
USER vosor

EXPOSE 8000
# Host rỗng: nghe cả IPv4 và IPv6, vì mạng riêng của Railway dùng cả hai
CMD ["uvicorn", "satelite.main:create_app", "--factory", "--host", "", "--port", "8000"]
