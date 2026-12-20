from collections import defaultdict
from collections.abc import Collection

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.models import Document, DocumentStats, Posting, Term
from app.services.ranking import CorpusStats


def _ready(scope: str):
    return (Document.dataset_scope == scope) & (Document.index_status == "ready")


def fetch_postings(session: Session, scope: str, mode: str, terms: Collection[str],
                   only_ids: Collection[int] | None = None) -> tuple[dict[str, int], dict[int, dict[str, int]]]:
    # df — в скольких документах встречается слово; tf — сколько раз в конкретном документе
    if not terms:
        return {}, {}
    stmt = (
        select(Term.term, Posting.document_id, Posting.tf)
        .join(Posting, Posting.term_id == Term.id)
        .join(Document, Document.id == Posting.document_id)
        .where(Term.mode == mode, Term.term.in_(list(terms)), _ready(scope))
    )
    df: dict[str, int] = defaultdict(int)
    doc_tf: dict[int, dict[str, int]] = defaultdict(dict)
    for term, doc_id, tf in session.execute(stmt):
        df[term] += 1
        if only_ids is None or doc_id in only_ids:
            doc_tf[doc_id][term] = tf
    return dict(df), dict(doc_tf)


def select_candidates(doc_tf: dict[int, dict[str, int]], terms: Collection[str], operator: str) -> set[int]:
    # AND — пересечение (нужны все термы запроса), OR — объединение (хотя бы один)
    if operator == "and":
        required = set(terms)
        return {doc_id for doc_id, tfs in doc_tf.items() if required <= tfs.keys()}
    return set(doc_tf)


def corpus_stats(session: Session, scope: str, mode: str) -> CorpusStats:
    count, total = session.execute(
        select(func.count(), func.coalesce(func.sum(DocumentStats.token_count), 0))
        .select_from(DocumentStats)
        .join(Document, Document.id == DocumentStats.document_id)
        .where(_ready(scope), DocumentStats.mode == mode)
    ).one()
    return CorpusStats(count, (int(total) / count) if count else 0.0)


def document_lengths(session: Session, ids: Collection[int], mode: str) -> dict[int, tuple[int, float]]:
    if not ids:
        return {}
    rows = session.execute(
        select(DocumentStats.document_id, DocumentStats.token_count, DocumentStats.tfidf_norm)
        .where(DocumentStats.mode == mode, DocumentStats.document_id.in_(list(ids)))
    )
    return {doc_id: (length, norm or 0.0) for doc_id, length, norm in rows}


def all_ready_ids(session: Session, scope: str) -> set[int]:
    return set(session.scalars(select(Document.id).where(_ready(scope))))
