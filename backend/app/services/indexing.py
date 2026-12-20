# Инвертированный индекс: для каждого терма храним список документов, где он встречается,
# сколько раз (tf) и на каких позициях.
# Заголовок и текст нумеруем подряд, но между ними пропускаем одну позицию, чтобы фраза
# не начиналась в названии и не заканчивалась в тексте. Пока позиции в ранжировании
# не участвуют — храним их на будущее, для фразового поиска.
# После любого изменения увеличиваем generation — по нему понимаем, что нормы TF-IDF надо пересчитать.

import threading
from collections import defaultdict
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass

from sqlalchemy import delete, func, select, text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models import Document, DocumentStats, IndexState, Posting, Term, utcnow
from app.services.morphology import MODES, Morphology, tokenize

INDEX_WRITE_LOCK = threading.RLock()
TERM_CHUNK = 5000


@dataclass(slots=True)
class DocumentTerms:
    token_count: int
    positions: dict[str, list[int]]


def analyze_document(morph: Morphology, title: str, body: str, modes: Sequence[str] = MODES) -> dict[str, DocumentTerms]:
    title_tokens = tokenize(title)
    tokens = title_tokens + tokenize(body, len(title_tokens) + 1)
    result = {}
    for mode in modes:
        positions: dict[str, list[int]] = defaultdict(list)
        for token in tokens:
            positions[morph.term(token, mode)].append(token.position)
        result[mode] = DocumentTerms(len(tokens), dict(positions))
    return result


def ensure_terms(session: Session, mode: str, terms: Iterable[str]) -> dict[str, int]:
    wanted = list(set(terms))
    ids: dict[str, int] = {}
    for start in range(0, len(wanted), TERM_CHUNK):
        chunk = wanted[start:start + TERM_CHUNK]
        ids.update(session.execute(select(Term.term, Term.id).where(Term.mode == mode, Term.term.in_(chunk))).all())
    missing = [t for t in wanted if t not in ids]
    # добавляем новые термы; если такой уже успели добавить, просто берём его id
    for start in range(0, len(missing), TERM_CHUNK):
        chunk = missing[start:start + TERM_CHUNK]
        stmt = pg_insert(Term).values([{"mode": mode, "term": t} for t in chunk]).on_conflict_do_nothing()
        ids.update(session.execute(stmt.returning(Term.term, Term.id)).all())
        rest = [t for t in chunk if t not in ids]
        if rest:
            ids.update(session.execute(select(Term.term, Term.id).where(Term.mode == mode, Term.term.in_(rest))).all())
    return ids


def _copy_postings(session: Session, rows: list[tuple[int, int, int, list[int]]]) -> None:
    if not rows:
        return
    # COPY вместо INSERT — так массовая запись в postings идёт намного быстрее
    raw = session.connection().connection.driver_connection
    with raw.cursor() as cursor:
        with cursor.copy("COPY postings (term_id, document_id, tf, positions) FROM STDIN (FORMAT BINARY)") as copy:
            copy.set_types(["int4", "int4", "int4", "int4[]"])
            for row in rows:
                copy.write_row(row)


def _delete_index(session: Session, doc_ids: list[int], modes: Sequence[str]) -> None:
    if not doc_ids:
        return
    posting_filter = Posting.document_id.in_(doc_ids)
    if set(modes) != set(MODES):
        posting_filter &= Posting.term_id.in_(select(Term.id).where(Term.mode.in_(modes)))
    session.execute(delete(Posting).where(posting_filter))
    session.execute(delete(DocumentStats).where(DocumentStats.document_id.in_(doc_ids), DocumentStats.mode.in_(modes)))


def bump_generation(session: Session, scopes: Iterable[str]) -> None:
    now = utcnow()
    for scope in set(scopes):
        stmt = pg_insert(IndexState).values(dataset_scope=scope, generation=1, norms_generation=-1, updated_at=now)
        stmt = stmt.on_conflict_do_update(
            index_elements=[IndexState.dataset_scope],
            set_={"generation": IndexState.generation + 1, "updated_at": now},
        )
        session.execute(stmt)


def write_index(session: Session, docs: Sequence[Document], morph: Morphology, modes: Sequence[str] = MODES) -> None:
    if not docs:
        return
    analyzed = {doc.id: analyze_document(morph, doc.title, doc.body, modes) for doc in docs}
    _delete_index(session, list(analyzed), modes)
    for mode in modes:
        term_ids = ensure_terms(session, mode, {t for a in analyzed.values() for t in a[mode].positions})
        _copy_postings(session, [
            (term_ids[term], doc_id, len(positions), positions)
            for doc_id, a in analyzed.items()
            for term, positions in a[mode].positions.items()
        ])
        session.execute(
            pg_insert(DocumentStats),
            [{"document_id": doc_id, "mode": mode, "token_count": a[mode].token_count} for doc_id, a in analyzed.items()],
        )
    for doc in docs:
        doc.index_status = "ready"
        doc.error_message = None
    bump_generation(session, (doc.dataset_scope for doc in docs))


def remove_from_index(session: Session, docs: Sequence[Document]) -> None:
    _delete_index(session, [d.id for d in docs], MODES)
    bump_generation(session, (doc.dataset_scope for doc in docs))


def rebuild_scope(
    session: Session,
    scope: str,
    morph: Morphology,
    modes: Sequence[str] = MODES,
    batch_size: int = 500,
    progress: Callable[[int, int], None] | None = None,
) -> int:
    # переиндексация всей области; документы с ошибкой извлечения пропускаем
    ids = session.scalars(
        select(Document.id)
        .where(Document.dataset_scope == scope, Document.index_status != "error")
        .order_by(Document.id)
    ).all()
    for start in range(0, len(ids), batch_size):
        docs = session.scalars(select(Document).where(Document.id.in_(ids[start:start + batch_size]))).all()
        write_index(session, docs, morph, modes)
        session.flush()
        if progress:
            progress(min(start + batch_size, len(ids)), len(ids))
    bump_generation(session, [scope])
    return len(ids)


def documents_with_surface_forms(session: Session, forms: Iterable[str]) -> list[Document]:
    forms = list(set(forms))
    if not forms:
        return []
    return list(session.scalars(
        select(Document)
        .join(Posting, Posting.document_id == Document.id)
        .join(Term, Term.id == Posting.term_id)
        .where(Term.mode == "surface", Term.term.in_(forms), Document.index_status == "ready")
        .distinct()
    ))


_NORMS_SQL = text("""
WITH scoped AS MATERIALIZED (
    SELECT s.document_id FROM document_stats s JOIN documents d ON d.id = s.document_id
    WHERE d.dataset_scope = :scope AND d.index_status = 'ready' AND s.mode = :mode
), mode_postings AS MATERIALIZED (
    SELECT p.term_id, p.document_id, p.tf
    FROM postings p
    JOIN scoped sc ON sc.document_id = p.document_id
    JOIN terms t ON t.id = p.term_id
    WHERE t.mode = :mode
), df AS MATERIALIZED (
    SELECT term_id, count(*)::float8 AS df FROM mode_postings GROUP BY term_id
), corpus AS (
    SELECT count(*)::float8 AS n FROM scoped
), norms AS (
    SELECT mp.document_id,
           sqrt(sum(power((1 + ln(mp.tf)) * (ln((corpus.n + 1) / (df.df + 1)) + 1), 2))) AS norm
    FROM mode_postings mp
    JOIN df ON df.term_id = mp.term_id
    CROSS JOIN corpus
    GROUP BY mp.document_id
)
UPDATE document_stats s SET tfidf_norm = COALESCE(norms.norm, 0)
FROM scoped LEFT JOIN norms ON norms.document_id = scoped.document_id
WHERE s.document_id = scoped.document_id AND s.mode = :mode
""")


def ensure_norms(session: Session, scope: str) -> None:
    # длины векторов документов для TF-IDF; пересчитываем, только если индекс менялся
    state = session.get(IndexState, scope)
    if state is None or state.norms_generation == state.generation:
        return
    with INDEX_WRITE_LOCK:
        session.rollback()
        # ещё раз проверяем под блокировкой: другой поток мог уже всё пересчитать
        state = session.get(IndexState, scope, with_for_update=True)
        if state is None or state.norms_generation == state.generation:
            session.rollback()
            return
        # без ANALYZE после большой загрузки PostgreSQL выбирает медленный план запроса
        session.execute(text("ANALYZE documents, document_stats, postings, terms"))
        for mode in MODES:
            session.execute(_NORMS_SQL, {"scope": scope, "mode": mode})
        state.norms_generation = state.generation
        session.commit()


def index_stats(session: Session, scope: str) -> dict:
    ready = (Document.dataset_scope == scope) & (Document.index_status == "ready")
    state = session.get(IndexState, scope)
    modes = {}
    for mode in MODES:
        docs, tokens = session.execute(
            select(func.count(), func.coalesce(func.sum(DocumentStats.token_count), 0))
            .select_from(DocumentStats).join(Document, Document.id == DocumentStats.document_id)
            .where(ready, DocumentStats.mode == mode)
        ).one()
        postings, terms = session.execute(
            select(func.count(), func.count(func.distinct(Posting.term_id)))
            .select_from(Posting)
            .join(Term, Term.id == Posting.term_id)
            .join(Document, Document.id == Posting.document_id)
            .where(ready, Term.mode == mode)
        ).one()
        modes[mode] = {
            "documents": docs,
            "terms": terms,
            "postings": postings,
            "total_tokens": int(tokens),
            "avg_tokens": (int(tokens) / docs) if docs else 0.0,
        }
    return {"generation": state.generation if state else 0, "updated_at": state.updated_at if state else None, "modes": modes}
