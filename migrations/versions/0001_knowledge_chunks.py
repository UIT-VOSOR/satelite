"""Bảng đoạn tài liệu của kho tri thức (ERD `ai.knowledge_chunks`)."""

from alembic import op

revision = "0001"
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE ai.knowledge_chunks (
            id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
            document_id bigint NOT NULL,
            section     varchar(255),
            content     text NOT NULL,
            embedding   vector(1536) NOT NULL,
            search_text tsvector NOT NULL
        )
    """)
    op.execute("CREATE INDEX knowledge_chunks_document_id_idx ON ai.knowledge_chunks (document_id)")
    op.execute("""
        COMMENT ON COLUMN ai.knowledge_chunks.document_id IS
        'knowledge_documents.id của Backend; không đặt khóa ngoại vì khác schema sở hữu'
    """)


def downgrade() -> None:
    op.execute("DROP TABLE ai.knowledge_chunks")
