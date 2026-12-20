from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.deps import get_session, morphology
from app.db.session import session_scope
from app.errors import NotFound
from app.models import MAIN_SCOPE, Document, Posting, Term
from app.schemas import IndexStats, JobOut, TermLookup
from app.services.indexing import INDEX_WRITE_LOCK, index_stats, rebuild_scope
from app.services.jobs import jobs
from app.services.morphology import Morphology, get_morphology, to_nfc, tokenize

router = APIRouter(tags=["Индекс"])


@router.get("/index/stats", response_model=IndexStats, summary="Статистика индекса")
def stats(session: Session = Depends(get_session)):
    result = index_stats(session, MAIN_SCOPE)
    by_status = dict(session.execute(
        select(Document.index_status, func.count()).where(Document.dataset_scope == MAIN_SCOPE)
        .group_by(Document.index_status)).all())
    return {**result, "documents_total": sum(by_status.values()), "documents_by_status": by_status}


@router.get("/index/terms", response_model=TermLookup, summary="Поиск терма и его postings")
def lookup_term(
    q: str = Query(..., min_length=1, max_length=100),
    mode: Literal["surface", "lemma"] = "lemma",
    limit: int = Query(50, ge=1, le=200),
    session: Session = Depends(get_session),
    morph: Morphology = Depends(morphology),
):
    tokens = tokenize(to_nfc(q.strip()))
    term = morph.term(tokens[0], mode) if tokens else None
    ready = (Document.dataset_scope == MAIN_SCOPE) & (Document.index_status == "ready")
    postings, df, total_tf = [], 0, 0
    if term:
        rows = session.execute(
            select(Posting.document_id, Document.title, Posting.tf, Posting.positions)
            .join(Term, Term.id == Posting.term_id).join(Document, Document.id == Posting.document_id)
            .where(Term.mode == mode, Term.term == term, ready)
            .order_by(Posting.tf.desc(), Posting.document_id)
        ).all()
        df = len(rows)
        total_tf = sum(r.tf for r in rows)
        postings = [{"document_id": r.document_id, "title": r.title, "tf": r.tf, "positions": r.positions[:30],
                     "positions_total": len(r.positions)} for r in rows[:limit]]
    similar = []
    if tokens:
        prefix = tokens[0].norm[:4] if mode == "surface" else (term or "")[:4]
        pattern = prefix.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        similar = [{"term": t, "df": c} for t, c in session.execute(
            select(Term.term, func.count()).join(Posting, Posting.term_id == Term.id)
            .join(Document, Document.id == Posting.document_id)
            .where(Term.mode == mode, Term.term.like(pattern, escape="\\"), Term.term != (term or ""), ready)
            .group_by(Term.term).order_by(func.count().desc(), Term.term).limit(12)
        )]
    return {"input": q, "mode": mode, "term": term, "df": df, "total_tf": total_tf, "postings": postings,
            "similar": similar}


@router.post("/index/rebuild", response_model=JobOut, summary="Полная переиндексация коллекции")
def rebuild():
    def work(job):
        with session_scope() as session, INDEX_WRITE_LOCK:
            count = rebuild_scope(session, MAIN_SCOPE, get_morphology(), progress=job.progress)
            session.commit()
        return {"documents": count}

    return jobs.start("rebuild", work, group="index")


@router.get("/jobs/{job_id}", response_model=JobOut, summary="Статус длительной операции")
def job_status(job_id: str):
    job = jobs.get(job_id)
    if job is None:
        raise NotFound("Задание не найдено (возможно, сервер был перезапущен)")
    return job
