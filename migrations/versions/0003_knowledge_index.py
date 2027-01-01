"""Trạng thái lập chỉ mục của từng tài liệu (hợp đồng Helpdesk, mục 5)."""

from alembic import op

revision = "0003"
down_revision = "0002"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.execute("""
        CREATE TABLE ai.knowledge_index (
            document_id          bigint PRIMARY KEY,
            status               varchar(20) NOT NULL DEFAULT 'INDEXING',
            error                text,
            replaces_document_id bigint,
            updated_at           timestamptz NOT NULL DEFAULT now(),
            CONSTRAINT knowledge_index_status_chk
                CHECK (status IN ('INDEXING', 'READY', 'FAILED')),
            CONSTRAINT knowledge_index_replaces_chk CHECK (replaces_document_id <> document_id)
        )
    """)
    op.execute("""
        COMMENT ON COLUMN ai.knowledge_index.replaces_document_id IS
        'Bản cũ, ngừng truy xuất khi bản này READY; không đặt khóa ngoại vì bản cũ có thể đã xóa'
    """)
    # Xóa tài liệu thì xóa luôn các đoạn, không để đoạn mồ côi vẫn được truy xuất
    op.execute("""
        ALTER TABLE ai.knowledge_chunks
        ADD CONSTRAINT knowledge_chunks_document_id_fkey
        FOREIGN KEY (document_id) REFERENCES ai.knowledge_index (document_id) ON DELETE CASCADE
    """)


def downgrade() -> None:
    op.execute("""
        ALTER TABLE ai.knowledge_chunks DROP CONSTRAINT knowledge_chunks_document_id_fkey
    """)
    op.execute("DROP TABLE ai.knowledge_index")
