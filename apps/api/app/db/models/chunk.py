from uuid import UUID

from pgvector.sqlalchemy import VECTOR
from sqlalchemy import (
    CheckConstraint,
    Computed,
    ForeignKeyConstraint,
    Index,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import TSVECTOR
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, Identified


class Chunk(Identified, Base):
    __tablename__ = "chunks"
    __table_args__ = (
        ForeignKeyConstraint(
            ["analysis_id", "file_id"],
            ["files.analysis_id", "files.id"],
            name="fk_chunks_file",
            ondelete="CASCADE",
        ),
        UniqueConstraint("analysis_id", "file_id", "ordinal", name="uq_chunks_position"),
        CheckConstraint("ordinal >= 0", name="ck_chunks_ordinal"),
        CheckConstraint("start_line >= 1 AND end_line >= start_line", name="ck_chunks_lines"),
        CheckConstraint("char_length(content) BETWEEN 1 AND 3000", name="ck_chunks_content"),
        Index("ix_chunks_search", "search_vector", postgresql_using="gin"),
        Index(
            "ix_chunks_embedding",
            "embedding",
            postgresql_using="hnsw",
            postgresql_ops={"embedding": "vector_cosine_ops"},
        ),
    )

    analysis_id: Mapped[UUID]
    file_id: Mapped[UUID]
    ordinal: Mapped[int]
    start_line: Mapped[int]
    end_line: Mapped[int]
    content: Mapped[str] = mapped_column(Text)
    embedding: Mapped[list[float]] = mapped_column(VECTOR(1024))
    search_vector: Mapped[str] = mapped_column(
        TSVECTOR, Computed("to_tsvector('simple'::regconfig, content)", persisted=True)
    )
