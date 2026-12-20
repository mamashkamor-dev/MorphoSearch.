# Поиск: разбираем запрос -> находим документы по индексу -> считаем баллы -> фильтры -> нужная страница

import threading
import time
from dataclasses import dataclass, field

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.errors import BadRequest, NotFound
from app.models import Document, SearchHistory, utcnow
from app.services import facets as facet_service
from app.services.indexing import ensure_norms
from app.services.morphology import Morphology, to_nfc
from app.services.ranking import ScoreBreakdown, bm25, tfidf_cosine
from app.services.retrieval import (
    all_ready_ids,
    corpus_stats,
    document_lengths,
    fetch_postings,
    select_candidates,
)
from app.services.snippets import highlight_ranges, make_snippet

MAX_QUERY_TERMS = 32  # плюс ограничение 500 символов в схеме запроса

# Блокировка на время поиска: пока меняется словарь и идёт переиндексация,
# поиск ждёт, чтобы не получить наполовину обновлённый индекс.
QUERY_GUARD = threading.RLock()


@dataclass(slots=True)
class SearchParams:
    query: str = ""
    mode: str = "lemma"
    ranking: str = "bm25"
    operator: str = "or"
    filters: dict[str, list] = field(default_factory=dict)
    page: int = 1
    page_size: int = 20
    sort: str = "relevance"


@dataclass(slots=True)
class Ranked:
    terms: list[str]
    scores: dict[int, ScoreBreakdown]
    df: dict[str, int]


def _query_terms(morph: Morphology, query: str, mode: str) -> list[str]:
    terms = morph.query_terms(query, mode)
    if len(terms) > MAX_QUERY_TERMS:
        raise BadRequest(f"Запрос содержит больше {MAX_QUERY_TERMS} слов")
    return terms


def score(session: Session, scope: str, morph: Morphology, query: str, mode: str, ranking: str,
          operator: str, only_ids: set[int] | None = None) -> Ranked:
    terms = _query_terms(morph, query, mode)
    unique_terms = list(dict.fromkeys(terms))
    df, doc_tf = fetch_postings(session, scope, mode, unique_terms, only_ids)
    candidates = select_candidates(doc_tf, unique_terms, operator)
    stats = corpus_stats(session, scope, mode)
    lengths = document_lengths(session, candidates, mode)
    scores = {}
    for doc_id in candidates:
        length, norm = lengths.get(doc_id, (0, 0.0))
        if ranking == "bm25":
            scores[doc_id] = bm25(terms, doc_tf[doc_id], length, stats, df)
        else:
            scores[doc_id] = tfidf_cosine(terms, doc_tf[doc_id], length, norm, stats, df)
    return Ranked(terms, scores, df)


def _load_meta(session: Session, ids: set[int]) -> list[facet_service.DocMeta]:
    if not ids:
        return []
    rows = session.execute(
        select(Document.id, Document.title, Document.category, Document.file_type,
               Document.publication_year, Document.author, Document.updated_at)
        .where(Document.id.in_(list(ids)))
    )
    return [facet_service.DocMeta(*row) for row in rows]


def _sort(metas: list[facet_service.DocMeta], scores: dict[int, ScoreBreakdown], sort: str, has_query: bool):
    if sort == "title":
        return sorted(metas, key=lambda m: (m.title.casefold(), m.id))
    # если запроса нет, сортировать по релевантности нечего — сортируем по дате
    if sort == "date" or not has_query:
        return sorted(metas, key=lambda m: (m.year is None, -(m.year or 0), m.id))
    return sorted(metas, key=lambda m: (-scores[m.id].score, m.id))


def search(session: Session, scope: str, morph: Morphology, params: SearchParams) -> dict:
    started = time.perf_counter_ns()
    query = to_nfc(params.query.strip())
    # для TF-IDF нужны актуальные длины векторов документов
    if params.ranking == "tfidf" and query:
        ensure_norms(session, scope)
    with QUERY_GUARD:
        if query:
            ranked = score(session, scope, morph, query, params.mode, params.ranking, params.operator)
            candidate_ids = set(ranked.scores)
        else:
            ranked = Ranked([], {}, {})
            candidate_ids = all_ready_ids(session, scope)
        has_terms = bool(ranked.terms)
        filters = facet_service.normalize_filters(params.filters)
        metas = _load_meta(session, candidate_ids)
        facets = facet_service.compute_facets(metas, filters)
        filtered = [m for m in metas if facet_service.matches(m, filters)]
        ordered = _sort(filtered, ranked.scores, params.sort, has_terms)
        offset = (params.page - 1) * params.page_size
        page = ordered[offset:offset + params.page_size]
        results = _build_results(session, morph, page, ranked, params.mode)
    elapsed_ms = (time.perf_counter_ns() - started) / 1e6
    return {
        "query": params.query,
        "terms": [{"term": t, "df": ranked.df.get(t, 0)} for t in dict.fromkeys(ranked.terms)],
        "mode": params.mode,
        "ranking": params.ranking,
        "operator": params.operator,
        "total": len(ordered),
        "page": params.page,
        "page_size": params.page_size,
        "sort": params.sort if has_terms or params.sort != "relevance" else "date",
        "elapsed_ms": elapsed_ms,
        "results": results,
        "facets": facets,
    }


def _build_results(session: Session, morph: Morphology, page: list[facet_service.DocMeta], ranked: Ranked,
                   mode: str) -> list[dict]:
    if not page:
        return []
    docs = {d.id: d for d in session.scalars(select(Document).where(Document.id.in_([m.id for m in page])))}
    term_set = set(ranked.terms)
    results = []
    for meta in page:
        doc = docs[meta.id]
        snippet = make_snippet(doc.body, highlight_ranges(doc.body, term_set, mode, morph))
        breakdown = ranked.scores.get(doc.id)
        results.append({
            "id": doc.id,
            "title": doc.title,
            "title_highlights": highlight_ranges(doc.title, term_set, mode, morph),
            "snippet": snippet.text,
            "highlights": snippet.highlights,
            "snippet_cut_start": snippet.cut_start,
            "snippet_cut_end": snippet.cut_end,
            "score": breakdown.score if breakdown else None,
            "matched_terms": [p.term for p in breakdown.terms if p.tf > 0] if breakdown else [],
            "category": doc.category,
            "author": doc.author,
            "year": doc.publication_year,
            "file_type": doc.file_type,
            "source_name": doc.source_name,
            "updated_at": doc.updated_at,
        })
    return results


def explain(session: Session, scope: str, morph: Morphology, query: str, mode: str, ranking: str,
            operator: str, document_id: int) -> dict:
    doc = session.get(Document, document_id)
    if doc is None or doc.dataset_scope != scope:
        raise NotFound("Документ не найден")
    query = to_nfc(query.strip())
    if not query:
        raise BadRequest("Пустой запрос нельзя объяснить")
    if ranking == "tfidf":
        ensure_norms(session, scope)
    with QUERY_GUARD:
        ranked = score(session, scope, morph, query, mode, ranking, operator, only_ids={document_id})
        stats = corpus_stats(session, scope, mode)
    breakdown = ranked.scores.get(document_id)
    return {
        "document_id": document_id,
        "title": doc.title,
        "mode": mode,
        "ranking": ranking,
        "operator": operator,
        "matched": breakdown is not None,
        "score": breakdown.score if breakdown else None,
        "documents": stats.documents,
        "avgdl": stats.avgdl,
        "doc_length": breakdown.doc_length if breakdown else None,
        "doc_norm": breakdown.doc_norm if breakdown else None,
        "query_norm": breakdown.query_norm if breakdown else None,
        "terms": [
            {"term": p.term, "query_tf": p.query_tf, "tf": p.tf, "df": p.df, "idf": p.idf,
             "weight": p.weight, "query_weight": p.query_weight, "contribution": p.contribution}
            for p in (breakdown.terms if breakdown else [])
        ],
    }


def highlight_document(session: Session, scope: str, morph: Morphology, query: str, mode: str, document_id: int) -> dict:
    doc = session.get(Document, document_id)
    if doc is None or doc.dataset_scope != scope:
        raise NotFound("Документ не найден")
    terms = list(dict.fromkeys(_query_terms(morph, to_nfc(query.strip()), mode)))
    term_set = set(terms)
    return {
        "document_id": document_id,
        "terms": terms,
        "title_highlights": highlight_ranges(doc.title, term_set, mode, morph),
        "body_highlights": highlight_ranges(doc.body, term_set, mode, morph),
    }


HISTORY_DEDUP_SECONDS = 2


def record_history(session: Session, scope: str, params: SearchParams, response: dict) -> None:
    # если тот же запрос пришёл повторно за пару секунд, в историю второй раз не пишем
    query = params.query.strip()
    if not query:
        return
    filters = {k: v for k, v in params.filters.items() if v}
    last = session.scalars(
        select(SearchHistory).where(SearchHistory.dataset_scope == scope)
        .order_by(SearchHistory.created_at.desc(), SearchHistory.id.desc()).limit(1)
    ).first()
    if last and (last.query, last.mode, last.ranking, last.operator, last.filters_json) == (
        query, params.mode, params.ranking, params.operator, filters
    ) and (utcnow() - last.created_at).total_seconds() < HISTORY_DEDUP_SECONDS:
        return
    session.add(SearchHistory(
        query=query, mode=params.mode, ranking=params.ranking, operator=params.operator, filters_json=filters,
        result_count=response["total"], elapsed_ms=response["elapsed_ms"], dataset_scope=scope,
    ))
    session.commit()
