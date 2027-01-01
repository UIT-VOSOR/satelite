"""Bảng checkpoint của LangGraph.

Tương đương `PostgresSaver.setup()` của langgraph-checkpoint-postgres 3.3 (migration 0 đến 9), viết
lại ở đây vì bản gốc dùng CREATE INDEX CONCURRENTLY, không chạy được trong transaction. Khi thư viện
thêm migration mới, test sẽ báo lỗi và cần thêm một revision tương ứng.
"""

from alembic import op

revision = "0002"
down_revision = "0001"
branch_labels = None
depends_on = None

TABLES = ("checkpoints", "checkpoint_blobs", "checkpoint_writes")


def upgrade() -> None:
    op.execute("CREATE TABLE ai.checkpoint_migrations (v integer PRIMARY KEY)")
    op.execute("""
        CREATE TABLE ai.checkpoints (
            thread_id            text NOT NULL,
            checkpoint_ns        text NOT NULL DEFAULT '',
            checkpoint_id        text NOT NULL,
            parent_checkpoint_id text,
            type                 text,
            checkpoint           jsonb NOT NULL,
            metadata             jsonb NOT NULL DEFAULT '{}',
            PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id)
        )
    """)
    op.execute("""
        CREATE TABLE ai.checkpoint_blobs (
            thread_id     text NOT NULL,
            checkpoint_ns text NOT NULL DEFAULT '',
            channel       text NOT NULL,
            version       text NOT NULL,
            type          text NOT NULL,
            blob          bytea,
            PRIMARY KEY (thread_id, checkpoint_ns, channel, version)
        )
    """)
    op.execute("""
        CREATE TABLE ai.checkpoint_writes (
            thread_id     text NOT NULL,
            checkpoint_ns text NOT NULL DEFAULT '',
            checkpoint_id text NOT NULL,
            task_id       text NOT NULL,
            idx           integer NOT NULL,
            channel       text NOT NULL,
            type          text,
            blob          bytea NOT NULL,
            task_path     text NOT NULL DEFAULT '',
            PRIMARY KEY (thread_id, checkpoint_ns, checkpoint_id, task_id, idx)
        )
    """)
    for table in TABLES:
        op.execute(f"CREATE INDEX {table}_thread_id_idx ON ai.{table} (thread_id)")
    op.execute("INSERT INTO ai.checkpoint_migrations (v) SELECT generate_series(0, 9)")


def downgrade() -> None:
    for table in (*TABLES, "checkpoint_migrations"):
        op.execute(f"DROP TABLE ai.{table}")
