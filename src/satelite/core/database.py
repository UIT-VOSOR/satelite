"""Kết nối PostgreSQL. AI Service chỉ dùng schema `ai` (AD-21)."""

import psycopg
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

SCHEMA = "ai"

# Đặt search_path ở đây để bảng không bao giờ bị tạo nhầm vào schema public.
# public đứng sau vì extension vector nằm ở đó.
_CONNECT_ARGS = {"options": f"-c search_path={SCHEMA},public", "connect_timeout": 5}


def connect(url: str) -> psycopg.Connection:
    return psycopg.connect(url, **_CONNECT_ARGS)


def create_pool(url: str) -> ConnectionPool:
    """Pool chưa mở. Dùng bản đồng bộ vì psycopg async không chạy trên event loop mặc định của
    Windows; endpoint dùng DB phải là hàm `def` thường để chạy trong threadpool.
    """
    return ConnectionPool(
        url,
        # autocommit, dict_row và prepare_threshold là yêu cầu của checkpointer LangGraph
        kwargs={
            **_CONNECT_ARGS,
            "autocommit": True,
            "row_factory": dict_row,
            "prepare_threshold": 0,
        },
        min_size=1,
        max_size=10,
        timeout=5,
        # Bỏ kết nối chết sau khi PostgreSQL khởi động lại
        check=ConnectionPool.check_connection,
        open=False,
    )
