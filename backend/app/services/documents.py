# Работа с документами: импорт, правка метаданных, переиндексация, удаление

import logging
import uuid
from dataclasses import dataclass, field
from pathlib import Path

from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.errors import BadRequest, Conflict, NotFound
from app.models import MAIN_SCOPE, Document
from app.services import ingestion
from app.services.indexing import INDEX_WRITE_LOCK, remove_from_index, write_index
from app.services.ingestion import DEFAULT_CATEGORY, ExtractionError, Record
from app.services.morphology import Morphology

log = logging.getLogger(__name__)


@dataclass(slots=True)
class ImportDefaults:
    category: str | None = None
    author: str | None = None
    year: int | None = None
    source_name: str | None = None


@dataclass(slots=True)
class ImportResult:
    file: str
    status: str
    message: str
    document_id: int | None = None
    title: str | None = None
    records: list["ImportResult"] = field(default_factory=list)


def _storage_dir() -> Path:
    path = get_settings().storage_dir
    path.mkdir(parents=True, exist_ok=True)
    return path


def _store_file(data: bytes, extension: str) -> str:
    name = f"{uuid.uuid4().hex}.{extension}"
    (_storage_dir() / name).write_bytes(data)
    return name


def _delete_stored(name: str | None) -> None:
    if not name or "/" in name or "\\" in name or ".." in name:
        return
    path = _storage_dir() / name
    try:
        path.unlink(missing_ok=True)
    except OSError:
        log.warning("Не удалось удалить файл хранилища %s", name)


def _read_stored(name: str) -> bytes:
    if "/" in name or "\\" in name or ".." in name:
        raise NotFound("Исходный файл недоступен")
    path = _storage_dir() / name
    if not path.is_file():
        raise NotFound("Исходный файл не найден в хранилище")
    return path.read_bytes()


def find_duplicate(session: Session, scope: str, digest: str, exclude_id: int | None = None) -> Document | None:
    stmt = select(Document).where(Document.dataset_scope == scope, Document.content_hash == digest)
    if exclude_id is not None:
        stmt = stmt.where(Document.id != exclude_id)
    return session.scalars(stmt).first()


def _index_new_document(session: Session, morph: Morphology, doc: Document) -> None:
    doc.index_status = "indexing"
    session.commit()
    with INDEX_WRITE_LOCK:
        try:
            write_index(session, [doc], morph)
            session.commit()
        except Exception:
            session.rollback()
            log.exception("Ошибка индексации документа %s", doc.id)
            doc = session.get(Document, doc.id)
            doc.index_status = "error"
            doc.error_message = "Ошибка при построении индекса; повторите переиндексацию"
            session.commit()


def add_record(session: Session, morph: Morphology, record: Record, scope: str = MAIN_SCOPE,
               storage_path: str | None = None, external_key: str | None = None) -> ImportResult:
    body = ingestion.clean_text(record.body)
    title = ingestion.clean_text(record.title)[:500] or "Без названия"
    digest = ingestion.content_hash(body)
    duplicate = find_duplicate(session, scope, digest)
    if duplicate:
        _delete_stored(storage_path)
        return ImportResult("", "duplicate", f"Дубликат документа «{duplicate.title}»", duplicate.id, duplicate.title)
    doc = Document(
        title=title, body=body, author=record.author, category=record.category or DEFAULT_CATEGORY,
        publication_year=record.year, source_name=record.source_name, file_type=record.file_type,
        storage_path=storage_path, content_hash=digest, dataset_scope=scope, index_status="pending",
        external_key=external_key,
    )
    session.add(doc)
    try:
        session.commit()
    except IntegrityError:
        session.rollback()
        _delete_stored(storage_path)
        return ImportResult("", "duplicate", "Дубликат документа")
    _index_new_document(session, morph, doc)
    if doc.index_status == "error":
        return ImportResult("", "error", doc.error_message or "Ошибка индексации", doc.id, doc.title)
    return ImportResult("", "imported", "Документ проиндексирован", doc.id, doc.title)


def _apply_defaults(record: Record, defaults: ImportDefaults) -> Record:
    record.category = record.category or defaults.category
    record.author = record.author or defaults.author
    record.year = record.year if record.year is not None else defaults.year
    record.source_name = record.source_name or defaults.source_name
    return record


def import_file(session: Session, morph: Morphology, filename: str, data: bytes,
                defaults: ImportDefaults, scope: str = MAIN_SCOPE) -> ImportResult:
    display = Path(filename.replace("\\", "/")).name or "без имени"
    extension = ingestion.extension_of(display)
    if extension not in ingestion.SUPPORTED_EXTENSIONS:
        return ImportResult(display, "error", "Неподдерживаемый формат. Допустимы TXT, DOCX, PDF, CSV, JSON")
    if len(data) > get_settings().max_file_bytes:
        return ImportResult(display, "error", f"Файл больше {get_settings().max_file_mb} МБ")
    if not data:
        return ImportResult(display, "error", "Пустой файл")
    if extension in ingestion.STRUCTURED_TYPES:
        return _import_structured(session, morph, display, extension, data, defaults, scope)
    try:
        text = ingestion.extract_text(extension, data)
    except ExtractionError as exc:
        return _register_failed_file(session, display, extension, data, str(exc), defaults, scope)
    record = _apply_defaults(Record(title=ingestion.safe_title(display), body=text, file_type=extension), defaults)
    digest = ingestion.content_hash(text)
    duplicate = find_duplicate(session, scope, digest)
    if duplicate:
        return ImportResult(display, "duplicate", f"Дубликат документа «{duplicate.title}»", duplicate.id, duplicate.title)
    result = add_record(session, morph, record, scope, storage_path=_store_file(data, extension))
    result.file = display
    return result


def _register_failed_file(session: Session, display: str, extension: str, data: bytes, message: str,
                          defaults: ImportDefaults, scope: str) -> ImportResult:
    digest = ingestion.raw_hash(data)
    duplicate = find_duplicate(session, scope, digest)
    if duplicate:
        return ImportResult(display, "error", f"{message}. Файл уже загружен ранее", duplicate.id, duplicate.title)
    doc = Document(
        title=ingestion.safe_title(display), body="", category=defaults.category or DEFAULT_CATEGORY,
        author=defaults.author, publication_year=defaults.year, source_name=defaults.source_name,
        file_type=extension, storage_path=_store_file(data, extension), content_hash=digest,
        dataset_scope=scope, index_status="error", error_message=message,
    )
    session.add(doc)
    session.commit()
    return ImportResult(display, "error", message, doc.id, doc.title)


def _import_structured(session: Session, morph: Morphology, display: str, extension: str, data: bytes,
                       defaults: ImportDefaults, scope: str) -> ImportResult:
    try:
        rows = ingestion.parse_structured(extension, data)
    except ExtractionError as exc:
        return ImportResult(display, "error", str(exc))
    results = []
    for index, (record, error) in enumerate(rows, start=1):
        if error:
            results.append(ImportResult(f"{display} #{index}", "error", error))
            continue
        result = add_record(session, morph, _apply_defaults(record, defaults), scope)
        result.file = f"{display} #{index}"
        results.append(result)
    imported = sum(r.status == "imported" for r in results)
    status = "imported" if imported else ("duplicate" if all(r.status == "duplicate" for r in results) else "error")
    return ImportResult(display, status, f"Записей: {len(results)}, добавлено: {imported}", records=results)


def get_document(session: Session, doc_id: int, scope: str = MAIN_SCOPE) -> Document:
    doc = session.get(Document, doc_id)
    if doc is None or doc.dataset_scope != scope:
        raise NotFound("Документ не найден")
    return doc


def list_documents(session: Session, query: str | None, category: str | None, status: str | None,
                   file_type: str | None, page: int, page_size: int, sort: str, scope: str = MAIN_SCOPE):
    stmt = select(Document).where(Document.dataset_scope == scope)
    if query:
        pattern = "%" + query.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        stmt = stmt.where(or_(Document.title.ilike(pattern, escape="\\"), Document.author.ilike(pattern, escape="\\")))
    if category:
        stmt = stmt.where(Document.category == category)
    if status:
        stmt = stmt.where(Document.index_status == status)
    if file_type:
        stmt = stmt.where(Document.file_type == file_type)
    total = session.scalar(select(func.count()).select_from(stmt.subquery()))
    order = {
        "title": (func.lower(Document.title), Document.id),
        "updated": (Document.updated_at.desc(), Document.id.desc()),
        "year": (Document.publication_year.desc().nulls_last(), Document.id),
        "category": (Document.category, func.lower(Document.title)),
        "status": (Document.index_status, Document.id),
    }[sort]
    items = session.scalars(stmt.order_by(*order).offset((page - 1) * page_size).limit(page_size)).all()
    categories = session.scalars(
        select(Document.category).where(Document.dataset_scope == scope).distinct().order_by(Document.category)
    ).all()
    return total, items, categories


def update_document(session: Session, morph: Morphology, doc: Document, changes: dict) -> Document:
    reindex = False
    if "title" in changes:
        title = ingestion.clean_text(changes["title"] or "")[:500]
        if not title:
            raise BadRequest("Название не может быть пустым")
        reindex |= title != doc.title
        doc.title = title
    if "body" in changes:
        body = ingestion.clean_text(changes["body"] or "")
        if not body:
            raise BadRequest("Текст документа не может быть пустым")
        if body != doc.body:
            digest = ingestion.content_hash(body)
            duplicate = find_duplicate(session, doc.dataset_scope, digest, exclude_id=doc.id)
            if duplicate:
                raise Conflict(f"Такой же текст уже есть в документе «{duplicate.title}»")
            doc.body = body
            doc.content_hash = digest
            reindex = True
    for key, attr in (("author", "author"), ("source_name", "source_name")):
        if key in changes:
            setattr(doc, attr, (changes[key] or "").strip() or None)
    if "category" in changes:
        doc.category = (changes["category"] or "").strip() or DEFAULT_CATEGORY
    if "publication_year" in changes:
        doc.publication_year = changes["publication_year"]
    if reindex and doc.body:
        with INDEX_WRITE_LOCK:
            write_index(session, [doc], morph)
            session.commit()
    else:
        session.commit()
    return doc


def reindex_document(session: Session, morph: Morphology, doc: Document) -> Document:
    if not doc.body:
        if not doc.storage_path:
            raise Conflict("У документа нет текста и исходного файла")
        try:
            text = ingestion.extract_text(doc.file_type, _read_stored(doc.storage_path))
        except ExtractionError as exc:
            doc.index_status = "error"
            doc.error_message = str(exc)
            session.commit()
            raise Conflict(str(exc)) from exc
        digest = ingestion.content_hash(text)
        duplicate = find_duplicate(session, doc.dataset_scope, digest, exclude_id=doc.id)
        if duplicate:
            raise Conflict(f"Текст совпадает с документом «{duplicate.title}»")
        doc.body = text
        doc.content_hash = digest
    with INDEX_WRITE_LOCK:
        write_index(session, [doc], morph)
        session.commit()
    return doc


def delete_documents(session: Session, docs: list[Document]) -> int:
    if not docs:
        return 0
    paths = [d.storage_path for d in docs]
    with INDEX_WRITE_LOCK:
        remove_from_index(session, docs)
        for doc in docs:
            session.delete(doc)
        session.commit()
    for path in paths:
        _delete_stored(path)
    return len(docs)
