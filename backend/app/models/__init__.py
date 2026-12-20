from datetime import UTC, datetime

from sqlalchemy import (
    JSON,
    BigInteger,
    CheckConstraint,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    SmallInteger,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import ARRAY
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

MAIN_SCOPE = "main"
EVAL_SCOPE = "eval"
MODES = ("surface", "lemma")
STATUSES = ("pending", "indexing", "ready", "error")


def utcnow() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class Document(Base):
    __tablename__ = "documents"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    external_key: Mapped[str | None] = mapped_column(String(64))
    title: Mapped[str] = mapped_column(String(500))
    body: Mapped[str] = mapped_column(Text, default="")
    author: Mapped[str | None] = mapped_column(String(255))
    category: Mapped[str] = mapped_column(String(120))
    publication_year: Mapped[int | None] = mapped_column(SmallInteger)
    source_name: Mapped[str | None] = mapped_column(String(255))
    file_type: Mapped[str] = mapped_column(String(10))
    storage_path: Mapped[str | None] = mapped_column(String(500))
    content_hash: Mapped[str] = mapped_column(String(70))
    dataset_scope: Mapped[str] = mapped_column(String(40), default=MAIN_SCOPE)
    index_status: Mapped[str] = mapped_column(String(20), default="pending")
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)

    __table_args__ = (
        UniqueConstraint("dataset_scope", "content_hash", name="uq_documents_scope_hash"),
        UniqueConstraint("dataset_scope", "external_key", name="uq_documents_scope_key"),
        CheckConstraint("index_status in ('pending','indexing','ready','error')", name="ck_documents_status"),
        Index("ix_documents_scope_status", "dataset_scope", "index_status"),
        Index("ix_documents_scope_category", "dataset_scope", "category"),
        Index("ix_documents_scope_year", "dataset_scope", "publication_year"),
        Index("ix_documents_scope_type", "dataset_scope", "file_type"),
    )


# длина документа в словах и норма вектора для TF-IDF
class DocumentStats(Base):
    __tablename__ = "document_stats"

    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True)
    mode: Mapped[str] = mapped_column(String(10), primary_key=True)
    token_count: Mapped[int] = mapped_column(Integer)
    tfidf_norm: Mapped[float | None] = mapped_column(Float)


# словарь индекса: все термы (отдельно для словоформ и для лемм)
class Term(Base):
    __tablename__ = "terms"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    mode: Mapped[str] = mapped_column(String(10))
    term: Mapped[str] = mapped_column(String(200))

    __table_args__ = (UniqueConstraint("mode", "term", name="uq_terms_mode_term"),)


# запись индекса: терм встречается в документе tf раз на таких-то позициях
class Posting(Base):
    __tablename__ = "postings"

    term_id: Mapped[int] = mapped_column(ForeignKey("terms.id", ondelete="CASCADE"), primary_key=True)
    document_id: Mapped[int] = mapped_column(ForeignKey("documents.id", ondelete="CASCADE"), primary_key=True)
    tf: Mapped[int] = mapped_column(Integer)
    positions: Mapped[list[int]] = mapped_column(ARRAY(Integer))

    __table_args__ = (Index("ix_postings_document", "document_id"),)


class IndexState(Base):
    __tablename__ = "index_state"

    dataset_scope: Mapped[str] = mapped_column(String(40), primary_key=True)
    generation: Mapped[int] = mapped_column(BigInteger, default=0)
    norms_generation: Mapped[int] = mapped_column(BigInteger, default=-1)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)


class LexiconOverride(Base):
    __tablename__ = "lexicon_overrides"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    surface_form: Mapped[str] = mapped_column(String(200), unique=True)
    lemma: Mapped[str] = mapped_column(String(200))
    note: Mapped[str | None] = mapped_column(String(500))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, onupdate=utcnow)


class SearchHistory(Base):
    __tablename__ = "search_history"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    query: Mapped[str] = mapped_column(String(500))
    mode: Mapped[str] = mapped_column(String(10))
    ranking: Mapped[str] = mapped_column(String(10))
    operator: Mapped[str] = mapped_column(String(3))
    filters_json: Mapped[dict] = mapped_column(JSON)
    result_count: Mapped[int] = mapped_column(Integer)
    elapsed_ms: Mapped[float] = mapped_column(Float)
    dataset_scope: Mapped[str] = mapped_column(String(40), default=MAIN_SCOPE)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow, index=True)


class EvaluationQuery(Base):
    __tablename__ = "evaluation_queries"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    dataset_id: Mapped[str] = mapped_column(String(40))
    query_key: Mapped[str] = mapped_column(String(20))
    query_text: Mapped[str] = mapped_column(String(500))
    description: Mapped[str | None] = mapped_column(Text)

    __table_args__ = (UniqueConstraint("dataset_id", "query_key", name="uq_eval_query_key"),)


class RelevanceJudgment(Base):
    __tablename__ = "relevance_judgments"

    query_id: Mapped[int] = mapped_column(ForeignKey("evaluation_queries.id", ondelete="CASCADE"), primary_key=True)
    document_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    grade: Mapped[int] = mapped_column(SmallInteger)

    __table_args__ = (CheckConstraint("grade between 0 and 3", name="ck_judgment_grade"),)


class BenchmarkRun(Base):
    __tablename__ = "benchmark_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    kind: Mapped[str] = mapped_column(String(20))
    dataset_id: Mapped[str] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), default="running")
    settings_json: Mapped[dict] = mapped_column(JSON)
    environment_json: Mapped[dict | None] = mapped_column(JSON)
    result_json: Mapped[dict | None] = mapped_column(JSON)
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=utcnow)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AppSetting(Base):
    __tablename__ = "app_settings"

    key: Mapped[str] = mapped_column(String(80), primary_key=True)
    value: Mapped[str] = mapped_column(Text)
