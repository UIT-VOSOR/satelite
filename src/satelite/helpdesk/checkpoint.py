from langgraph.checkpoint.postgres import PostgresSaver
from psycopg_pool import ConnectionPool


def create_checkpointer(pool: ConnectionPool) -> PostgresSaver:
    """Bảng do Alembic tạo, không gọi `setup()`."""
    return PostgresSaver(pool)


def thread_id(conversation_id: int) -> str:
    """Mỗi hội thoại của Backend là một thread của LangGraph."""
    return str(conversation_id)
