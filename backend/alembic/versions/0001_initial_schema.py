"""initial schema

Revision ID: 0001
Revises: 
Create Date: 2026-11-26 21:32:31.308627
"""
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

revision = '0001'
down_revision = None
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table('app_settings',
    sa.Column('key', sa.String(length=80), nullable=False),
    sa.Column('value', sa.Text(), nullable=False),
    sa.PrimaryKeyConstraint('key')
    )
    op.create_table('benchmark_runs',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('kind', sa.String(length=20), nullable=False),
    sa.Column('dataset_id', sa.String(length=40), nullable=False),
    sa.Column('status', sa.String(length=20), nullable=False),
    sa.Column('settings_json', sa.JSON(), nullable=False),
    sa.Column('environment_json', sa.JSON(), nullable=True),
    sa.Column('result_json', sa.JSON(), nullable=True),
    sa.Column('error_message', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('documents',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('external_key', sa.String(length=64), nullable=True),
    sa.Column('title', sa.String(length=500), nullable=False),
    sa.Column('body', sa.Text(), nullable=False),
    sa.Column('author', sa.String(length=255), nullable=True),
    sa.Column('category', sa.String(length=120), nullable=False),
    sa.Column('publication_year', sa.SmallInteger(), nullable=True),
    sa.Column('source_name', sa.String(length=255), nullable=True),
    sa.Column('file_type', sa.String(length=10), nullable=False),
    sa.Column('storage_path', sa.String(length=500), nullable=True),
    sa.Column('content_hash', sa.String(length=70), nullable=False),
    sa.Column('dataset_scope', sa.String(length=40), nullable=False),
    sa.Column('index_status', sa.String(length=20), nullable=False),
    sa.Column('error_message', sa.Text(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint("index_status in ('pending','indexing','ready','error')", name='ck_documents_status'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('dataset_scope', 'content_hash', name='uq_documents_scope_hash'),
    sa.UniqueConstraint('dataset_scope', 'external_key', name='uq_documents_scope_key')
    )
    op.create_index('ix_documents_scope_category', 'documents', ['dataset_scope', 'category'], unique=False)
    op.create_index('ix_documents_scope_status', 'documents', ['dataset_scope', 'index_status'], unique=False)
    op.create_index('ix_documents_scope_type', 'documents', ['dataset_scope', 'file_type'], unique=False)
    op.create_index('ix_documents_scope_year', 'documents', ['dataset_scope', 'publication_year'], unique=False)
    op.create_table('evaluation_queries',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('dataset_id', sa.String(length=40), nullable=False),
    sa.Column('query_key', sa.String(length=20), nullable=False),
    sa.Column('query_text', sa.String(length=500), nullable=False),
    sa.Column('description', sa.Text(), nullable=True),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('dataset_id', 'query_key', name='uq_eval_query_key')
    )
    op.create_table('index_state',
    sa.Column('dataset_scope', sa.String(length=40), nullable=False),
    sa.Column('generation', sa.BigInteger(), nullable=False),
    sa.Column('norms_generation', sa.BigInteger(), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('dataset_scope')
    )
    op.create_table('lexicon_overrides',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('surface_form', sa.String(length=200), nullable=False),
    sa.Column('lemma', sa.String(length=200), nullable=False),
    sa.Column('note', sa.String(length=500), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('surface_form')
    )
    op.create_table('search_history',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('query', sa.String(length=500), nullable=False),
    sa.Column('mode', sa.String(length=10), nullable=False),
    sa.Column('ranking', sa.String(length=10), nullable=False),
    sa.Column('operator', sa.String(length=3), nullable=False),
    sa.Column('filters_json', sa.JSON(), nullable=False),
    sa.Column('result_count', sa.Integer(), nullable=False),
    sa.Column('elapsed_ms', sa.Float(), nullable=False),
    sa.Column('dataset_scope', sa.String(length=40), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_search_history_created_at'), 'search_history', ['created_at'], unique=False)
    op.create_table('terms',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('mode', sa.String(length=10), nullable=False),
    sa.Column('term', sa.String(length=200), nullable=False),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('mode', 'term', name='uq_terms_mode_term')
    )
    op.create_table('document_stats',
    sa.Column('document_id', sa.Integer(), nullable=False),
    sa.Column('mode', sa.String(length=10), nullable=False),
    sa.Column('token_count', sa.Integer(), nullable=False),
    sa.Column('tfidf_norm', sa.Float(), nullable=True),
    sa.ForeignKeyConstraint(['document_id'], ['documents.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('document_id', 'mode')
    )
    op.create_table('postings',
    sa.Column('term_id', sa.Integer(), nullable=False),
    sa.Column('document_id', sa.Integer(), nullable=False),
    sa.Column('tf', sa.Integer(), nullable=False),
    sa.Column('positions', postgresql.ARRAY(sa.Integer()), nullable=False),
    sa.ForeignKeyConstraint(['document_id'], ['documents.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['term_id'], ['terms.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('term_id', 'document_id')
    )
    op.create_index('ix_postings_document', 'postings', ['document_id'], unique=False)
    op.create_table('relevance_judgments',
    sa.Column('query_id', sa.Integer(), nullable=False),
    sa.Column('document_key', sa.String(length=64), nullable=False),
    sa.Column('grade', sa.SmallInteger(), nullable=False),
    sa.CheckConstraint('grade between 0 and 3', name='ck_judgment_grade'),
    sa.ForeignKeyConstraint(['query_id'], ['evaluation_queries.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('query_id', 'document_key')
    )


def downgrade() -> None:
    op.drop_table('relevance_judgments')
    op.drop_index('ix_postings_document', table_name='postings')
    op.drop_table('postings')
    op.drop_table('document_stats')
    op.drop_table('terms')
    op.drop_index(op.f('ix_search_history_created_at'), table_name='search_history')
    op.drop_table('search_history')
    op.drop_table('lexicon_overrides')
    op.drop_table('index_state')
    op.drop_table('evaluation_queries')
    op.drop_index('ix_documents_scope_year', table_name='documents')
    op.drop_index('ix_documents_scope_type', table_name='documents')
    op.drop_index('ix_documents_scope_status', table_name='documents')
    op.drop_index('ix_documents_scope_category', table_name='documents')
    op.drop_table('documents')
    op.drop_table('benchmark_runs')
    op.drop_table('app_settings')
