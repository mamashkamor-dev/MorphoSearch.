# Загрузка демонстрационных документов из data/demo

import hashlib
import json
from collections.abc import Callable
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.errors import AppError
from app.models import EVAL_SCOPE, AppSetting, Document
from app.services import ingestion
from app.services.documents import _store_file, add_record, delete_documents
from app.services.ingestion import Record
from app.services.morphology import Morphology

DEMO_FLAG = "demo_seeded"
EVAL_CHECKSUM = "eval_corpus_checksum"


def demo_dir() -> Path:
    return get_settings().data_dir / "demo"


def load_manifest() -> list[dict]:
    path = demo_dir() / "documents.jsonl"
    if not path.is_file():
        raise AppError(500, "Не найден файл демонстрационного корпуса data/demo/documents.jsonl")
    with path.open(encoding="utf-8") as fh:
        return [json.loads(line) for line in fh if line.strip()]


def _file_path(relative: str) -> Path:
    base = demo_dir().resolve()
    path = (base / relative).resolve()
    if base not in path.parents:
        raise AppError(500, f"Недопустимый путь в манифесте корпуса: {relative}")
    return path


def corpus_checksum() -> str:
    digest = hashlib.sha256((demo_dir() / "documents.jsonl").read_bytes())
    for item in load_manifest():
        if item.get("file"):
            digest.update(_file_path(item["file"]).read_bytes())
    return digest.hexdigest()


def _record(item: dict) -> tuple[Record, bytes | None, str]:
    if item.get("file"):
        data = _file_path(item["file"]).read_bytes()
        file_type = ingestion.extension_of(item["file"])
        body = ingestion.extract_text(file_type, data)
    else:
        data, file_type, body = None, "txt", item["body"]
    record = Record(
        title=item["title"], body=body, author=item.get("author"), category=item.get("category"),
        year=item.get("year"), source_name=item.get("source"), file_type=file_type,
    )
    return record, data, file_type


def seed(session: Session, morph: Morphology, scope: str,
         progress: Callable[[int, int], None] | None = None) -> dict:
    manifest = load_manifest()
    existing = set(session.scalars(select(Document.external_key).where(
        Document.dataset_scope == scope, Document.external_key.is_not(None))))
    counts = {"imported": 0, "duplicate": 0, "error": 0, "skipped": 0}
    for index, item in enumerate(manifest, start=1):
        if item["key"] in existing:
            counts["skipped"] += 1
        else:
            record, data, file_type = _record(item)
            storage = _store_file(data, file_type) if data is not None else None
            result = add_record(session, morph, record, scope, storage_path=storage, external_key=item["key"])
            counts[result.status] += 1
        if progress:
            progress(index, len(manifest))
    return counts


def get_setting(session: Session, key: str) -> str | None:
    item = session.get(AppSetting, key)
    return item.value if item else None


def set_setting(session: Session, key: str, value: str) -> None:
    item = session.get(AppSetting, key)
    if item:
        item.value = value
    else:
        session.add(AppSetting(key=key, value=value))
    session.commit()


def ensure_eval_corpus(session: Session, morph: Morphology, progress=None) -> dict:
    # для оценки качества держим отдельную копию корпуса; перезагружаем, только если файлы изменились
    checksum = corpus_checksum()
    manifest_keys = {item["key"] for item in load_manifest()}
    docs = list(session.scalars(select(Document).where(Document.dataset_scope == EVAL_SCOPE)))
    ready_keys = {d.external_key for d in docs if d.index_status == "ready"}
    if get_setting(session, EVAL_CHECKSUM) == checksum and ready_keys == manifest_keys:
        return {"reloaded": False, "documents": len(docs), "checksum": checksum}
    delete_documents(session, docs)
    seed(session, morph, EVAL_SCOPE, progress)
    set_setting(session, EVAL_CHECKSUM, checksum)
    count = len(session.scalars(select(Document.id).where(Document.dataset_scope == EVAL_SCOPE)).all())
    return {"reloaded": True, "documents": count, "checksum": checksum}
