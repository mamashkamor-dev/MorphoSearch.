from typing import Literal

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.api.deps import get_session, morphology
from app.config import get_settings
from app.db.session import session_scope
from app.errors import AppError, BadRequest
from app.models import MAIN_SCOPE, Document
from app.schemas import DocumentDetail, DocumentList, DocumentUpdate, IdList, ImportResponse, JobOut
from app.services import demo
from app.services import documents as document_service
from app.services.documents import ImportDefaults
from app.services.jobs import jobs
from app.services.morphology import Morphology, get_morphology

router = APIRouter(prefix="/documents", tags=["Документы"])


def _optional(value: str | None) -> str | None:
    return value.strip() or None if value else None


@router.get("", response_model=DocumentList, summary="Список документов")
def list_documents(
    q: str | None = Query(None, max_length=200),
    category: str | None = Query(None, max_length=120),
    status: Literal["pending", "indexing", "ready", "error"] | None = None,
    file_type: str | None = Query(None, max_length=10),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    sort: Literal["title", "updated", "year", "category", "status"] = "updated",
    session: Session = Depends(get_session),
):
    total, items, categories = document_service.list_documents(session, q, category, status, file_type, page,
                                                               page_size, sort)
    return {"total": total, "page": page, "page_size": page_size, "items": items, "categories": categories}


@router.post("/import", response_model=ImportResponse, summary="Пакетная загрузка файлов")
def import_documents(
    files: list[UploadFile] = File(...),
    category: str | None = Form(None, max_length=120),
    author: str | None = Form(None, max_length=255),
    year: int | None = Form(None, ge=1000, le=2100),
    source_name: str | None = Form(None, max_length=255),
    session: Session = Depends(get_session),
    morph: Morphology = Depends(morphology),
):
    settings = get_settings()
    defaults = ImportDefaults(_optional(category), _optional(author), year, _optional(source_name))
    payloads, total = [], 0
    for upload in files:
        data = upload.file.read(settings.max_file_bytes + 1)
        total += len(data)
        if total > settings.max_request_bytes:
            raise AppError(413, f"Суммарный размер запроса больше {settings.max_request_mb} МБ")
        payloads.append((upload.filename or "без имени", data))
    results = [document_service.import_file(session, morph, name, data, defaults) for name, data in payloads]
    return {"results": results}


@router.post("/seed-demo", response_model=JobOut, summary="Добавить недостающие документы демонстрационного корпуса")
def seed_demo():
    def work(job):
        with session_scope() as session:
            counts = demo.seed(session, get_morphology(), MAIN_SCOPE, lambda d, t: job.progress(d, t))
            demo.set_setting(session, demo.DEMO_FLAG, "1")
            return counts

    return jobs.start("seed", work, group="index")


@router.post("/bulk-delete", summary="Удалить несколько документов")
def bulk_delete(payload: IdList, session: Session = Depends(get_session)):
    docs = list(session.scalars(select(Document).where(Document.id.in_(payload.ids),
                                                       Document.dataset_scope == MAIN_SCOPE)))
    return {"deleted": document_service.delete_documents(session, docs)}


@router.post("/bulk-reindex", summary="Переиндексировать несколько документов")
def bulk_reindex(payload: IdList, session: Session = Depends(get_session), morph: Morphology = Depends(morphology)):
    docs = list(session.scalars(select(Document).where(Document.id.in_(payload.ids),
                                                       Document.dataset_scope == MAIN_SCOPE)))
    done, errors = 0, []
    for doc in docs:
        try:
            document_service.reindex_document(session, morph, doc)
            done += 1
        except AppError as exc:
            errors.append({"id": doc.id, "title": doc.title, "message": exc.message})
    return {"reindexed": done, "errors": errors}


@router.get("/{doc_id}", response_model=DocumentDetail, summary="Метаданные и текст")
def get_document(doc_id: int, session: Session = Depends(get_session)):
    return document_service.get_document(session, doc_id)


@router.patch("/{doc_id}", response_model=DocumentDetail, summary="Редактирование документа")
def update_document(doc_id: int, payload: DocumentUpdate, session: Session = Depends(get_session),
                    morph: Morphology = Depends(morphology)):
    doc = document_service.get_document(session, doc_id)
    changes = payload.model_dump(exclude_unset=True)
    if not changes:
        raise BadRequest("Нет изменений")
    return document_service.update_document(session, morph, doc, changes)


@router.delete("/{doc_id}", summary="Удаление документа")
def delete_document(doc_id: int, session: Session = Depends(get_session)):
    doc = document_service.get_document(session, doc_id)
    return {"deleted": document_service.delete_documents(session, [doc])}


@router.post("/{doc_id}/reindex", response_model=DocumentDetail, summary="Переиндексация документа")
def reindex_document(doc_id: int, session: Session = Depends(get_session), morph: Morphology = Depends(morphology)):
    doc = document_service.get_document(session, doc_id)
    return document_service.reindex_document(session, morph, doc)
