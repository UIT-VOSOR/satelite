import logging

from alembic import context
from sqlalchemy import create_engine, pool

from satelite.core.config import Settings
from satelite.core.database import SCHEMA, connect

logging.basicConfig(level=logging.INFO, format="%(message)s")


def run_migrations() -> None:
    # Test truyền URL qua attributes; bình thường lấy từ cấu hình của service
    url = context.config.attributes.get("database_url") or (
        Settings().database_url.get_secret_value()
    )
    engine = create_engine(
        "postgresql+psycopg://", creator=lambda: connect(url), poolclass=pool.NullPool
    )
    with engine.connect() as connection:
        context.configure(connection=connection, version_table_schema=SCHEMA)
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    raise SystemExit("Không hỗ trợ chế độ --sql")
run_migrations()
