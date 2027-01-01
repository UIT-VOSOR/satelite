"""Chạy trên PostgreSQL tạm (Testcontainers), cần Docker đang chạy."""

from pathlib import Path

import psycopg
import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from langgraph.checkpoint.base import empty_checkpoint
from langgraph.checkpoint.postgres import PostgresSaver
from testcontainers.community.postgres import PostgresContainer

from satelite.core.config import Settings
from satelite.core.database import connect, create_pool
from satelite.helpdesk.checkpoint import create_checkpointer, thread_id
from satelite.main import create_app

from .conftest import REQUEST_ID, TOKEN
from .test_core import assert_problem

ROOT = Path(__file__).parents[1]
CHECKPOINT_TABLES = ("checkpoints", "checkpoint_blobs", "checkpoint_writes")


@pytest.fixture(scope="session")
def database_url():
    """DB đã chạy bootstrap và migration như khi triển khai, kèm một bảng nghiệp vụ giả."""
    container = PostgresContainer("pgvector/pgvector:pg17", username="postgres", driver=None)
    container.with_volume_mapping(ROOT / "migrations/bootstrap.sql", "/bootstrap.sql")
    with container as pg:
        admin_url = pg.get_connection_url()

        def bootstrap(password):
            args = ["-v", "ON_ERROR_STOP=1", "-v", f"ai_password={password}"]
            command_line = ["psql", "-U", "postgres", "-d", pg.dbname, *args]
            result = pg.exec([*command_line, "-f", "/bootstrap.sql"])
            assert result.exit_code == 0, result.output

        bootstrap("cu")
        bootstrap("mat'khau")  # Chạy lại được, và mật khẩu có ký tự đặc biệt
        with psycopg.connect(admin_url) as admin:
            admin.execute("CREATE TABLE public.accounts (id bigint)")

        url = psycopg.conninfo.make_conninfo(admin_url, user="vosor_ai", password="mat'khau")
        config = Config(toml_file=ROOT / "pyproject.toml")
        config.attributes["database_url"] = url
        command.upgrade(config, "head")
        command.downgrade(config, "base")
        command.upgrade(config, "head")
        yield url


@pytest.fixture
def db(database_url):
    with connect(database_url) as connection:
        yield connection
        connection.rollback()


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM public.accounts",
        "INSERT INTO public.accounts VALUES (1)",
        "DROP TABLE public.accounts",
        "CREATE TABLE public.other (id int)",
        "CREATE SCHEMA other",
        "CREATE ROLE other",
    ],
)
def test_account_is_limited_to_ai_schema(db, sql):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        db.execute(sql)


def test_every_table_is_in_ai_schema(db):
    rows = db.execute("SELECT schemaname, tablename FROM pg_tables WHERE tableowner = 'vosor_ai'")
    assert set(rows) == {
        ("ai", name)
        for name in (
            "alembic_version",
            "knowledge_chunks",
            "knowledge_index",
            "checkpoint_migrations",
            *CHECKPOINT_TABLES,
        )
    }


def test_knowledge_index_rules(db):
    db.execute("INSERT INTO knowledge_index (document_id, replaces_document_id) VALUES (8, 7)")
    assert db.execute("SELECT status, error FROM knowledge_index").fetchall() == [
        ("INDEXING", None)
    ]
    db.execute("""
        INSERT INTO knowledge_chunks (document_id, content, embedding, search_text)
        VALUES (8, 'a', array_fill(1, ARRAY[1536])::vector, '')
    """)
    db.execute("DELETE FROM knowledge_index WHERE document_id = 8")
    assert db.execute("SELECT count(*) FROM knowledge_chunks").fetchone() == (0,)


@pytest.mark.parametrize(
    ("sql", "error"),
    [
        (
            "INSERT INTO knowledge_index (document_id, status) VALUES (1, 'DONE')",
            psycopg.errors.CheckViolation,
        ),
        (
            "INSERT INTO knowledge_index (document_id, replaces_document_id) VALUES (1, 1)",
            psycopg.errors.CheckViolation,
        ),
        (
            "INSERT INTO knowledge_chunks (document_id, content, embedding, search_text) "
            "VALUES (1, 'a', array_fill(1, ARRAY[1536])::vector, '')",
            psycopg.errors.ForeignKeyViolation,
        ),
    ],
)
def test_knowledge_tables_reject_invalid_rows(db, sql, error):
    with pytest.raises(error):
        db.execute(sql)


def test_knowledge_chunks_supports_vector_and_full_text(db):
    db.execute("INSERT INTO knowledge_index (document_id) VALUES (7)")
    insert = """
        INSERT INTO knowledge_chunks (document_id, section, content, embedding, search_text)
        VALUES (7, 'Điều 1', %(text)s, %(vector)s::vector, to_tsvector('simple', %(text)s))
    """
    db.execute(insert, {"text": "thanh toán tài trợ", "vector": str([1.0] + [0.0] * 1535)})
    db.execute(insert, {"text": "xác minh tổ chức", "vector": str([0.0] * 1535 + [1.0])})
    nearest = "SELECT content FROM knowledge_chunks ORDER BY embedding <=> %s::vector LIMIT 1"
    assert db.execute(nearest, [str([0.9] + [0.1] * 1535)]).fetchone() == ("thanh toán tài trợ",)
    match = """
        SELECT content FROM knowledge_chunks
        WHERE search_text @@ plainto_tsquery('simple', 'xác minh')
    """
    assert db.execute(match).fetchall() == [("xác minh tổ chức",)]
    with pytest.raises(psycopg.errors.DataException):
        db.execute(insert, {"text": "sai số chiều", "vector": "[1,2,3]"})


def test_checkpoint_schema_matches_library(database_url, db):
    """Lỗi ở đây nghĩa là thư viện có migration mới: thêm một revision Alembic tương ứng."""
    (version,) = db.execute("SELECT max(v) FROM checkpoint_migrations").fetchone()
    assert version == len(PostgresSaver.MIGRATIONS) - 1

    # Bảng do Alembic tạo phải giống hệt bảng do setup() của thư viện tạo
    describe = """
        SELECT table_name, column_name, data_type, is_nullable, column_default
        FROM information_schema.columns
        WHERE table_schema = %s AND table_name LIKE 'checkpoint%%'
    """
    ours = set(db.execute(describe, ["ai"]))
    indexes = "SELECT indexname FROM pg_indexes WHERE schemaname = %s AND indexname LIKE 'check%%'"
    our_indexes = set(db.execute(indexes, ["ai"]))
    with psycopg.connect(database_url, autocommit=True) as admin:
        admin.execute("SET search_path = pg_temp")
        PostgresSaver(_dict_rows(admin)).setup()
        admin.row_factory = psycopg.rows.tuple_row
        (temp,) = admin.execute("SELECT pg_my_temp_schema()::regnamespace::text").fetchone()
        assert set(admin.execute(describe, [temp])) == ours
        assert set(admin.execute(indexes, [temp])) == our_indexes


def _dict_rows(connection):
    connection.row_factory = psycopg.rows.dict_row
    return connection


@pytest.fixture
def db_client(database_url):
    settings = Settings(_env_file=None, internal_token=TOKEN, database_url=database_url)
    headers = {"X-Internal-Token": TOKEN, "X-Request-Id": REQUEST_ID}
    with TestClient(create_app(settings), headers=headers) as client:
        yield client


def test_delete_conversation_removes_only_its_checkpoints(database_url, db_client):
    def threads(table):
        with connect(database_url) as connection:
            return {t for (t,) in connection.execute(f"SELECT thread_id FROM {table}")}

    with create_pool(database_url) as pool:
        saver = create_checkpointer(pool)
        for conversation in (501, 5011):
            checkpoint = empty_checkpoint()
            checkpoint["channel_values"] = {"messages": ["xin chào"]}
            checkpoint["channel_versions"] = {"messages": "1"}
            config = {"configurable": {"thread_id": thread_id(conversation), "checkpoint_ns": ""}}
            saved = saver.put(config, checkpoint, {}, {"messages": "1"})
            saver.put_writes(saved, [("messages", "trả lời")], "task")
    assert all(threads(t) == {"501", "5011"} for t in CHECKPOINT_TABLES)

    url = "/internal/v1/helpdesk/conversations/501"
    response = db_client.delete(url)
    assert (response.status_code, response.content) == (204, b"")
    assert all(threads(t) == {"5011"} for t in CHECKPOINT_TABLES)
    assert db_client.delete(url).status_code == 204


def test_delete_conversation_validates_id(client):
    response = client.delete("/internal/v1/helpdesk/conversations/abc")
    problem = assert_problem(response, 400, "VALIDATION_FAILED")
    assert problem["errors"][0]["field"] == "conversation_id"


def test_database_down_returns_503_but_service_still_runs(app, client, log_output):
    with client:  # Chạy lifespan: mở pool tới địa chỉ không có DB
        assert client.get("/internal/health").status_code == 200
        response = client.delete("/internal/v1/helpdesk/conversations/1")
        assert_problem(response, 503, "SERVICE_UNAVAILABLE")
    assert "psycopg_pool.PoolTimeout" in log_output.getvalue()
