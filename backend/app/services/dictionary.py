# Пользовательский словарь: можно указать, к какой лемме приводить словоформу,
# если pymorphy ошибается. После изменения правила переиндексируем документы с этим словом.
# Если что-то пошло не так — откатываем всё и возвращаем старые правила.

from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.errors import BadRequest, Conflict, NotFound
from app.models import LexiconOverride
from app.services.indexing import INDEX_WRITE_LOCK, documents_with_surface_forms, write_index
from app.services.morphology import Morphology, fold, is_single_term, to_nfc
from app.services.search import QUERY_GUARD


def load_overrides(session: Session, morph: Morphology) -> None:
    rows = session.execute(select(LexiconOverride.surface_form, LexiconOverride.lemma))
    morph.set_overrides(dict(rows.all()))


def _normalize_term(value: str, label: str) -> str:
    value = to_nfc((value or "").strip())
    if not value:
        raise BadRequest(f"Поле «{label}» не заполнено")
    if not is_single_term(value):
        raise BadRequest(f"Поле «{label}» должно содержать одно слово без пробелов и знаков препинания")
    return fold(value)


def list_overrides(session: Session, query: str | None) -> list[LexiconOverride]:
    stmt = select(LexiconOverride).order_by(LexiconOverride.surface_form)
    if query:
        # экранируем % и _, чтобы LIKE искал их как обычные символы
        pattern = "%" + fold(query.strip()).replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"
        stmt = stmt.where(or_(LexiconOverride.surface_form.like(pattern, escape="\\"),
                              LexiconOverride.lemma.like(pattern, escape="\\")))
    return list(session.scalars(stmt))


def count_overrides(session: Session) -> int:
    return session.scalar(select(func.count()).select_from(LexiconOverride)) or 0


def _apply(session: Session, morph: Morphology, affected_forms: set[str]) -> int:
    session.flush()
    new_map = dict(session.execute(select(LexiconOverride.surface_form, LexiconOverride.lemma)).all())
    previous = dict(morph.overrides)
    with QUERY_GUARD:
        morph.set_overrides(new_map)
        try:
            docs = documents_with_surface_forms(session, affected_forms)
            write_index(session, docs, morph, modes=("lemma",))
            session.commit()
        except Exception:
            session.rollback()
            morph.set_overrides(previous)
            raise
    return len(docs)


def create_override(session: Session, morph: Morphology, surface: str, lemma: str, note: str | None):
    surface_form = _normalize_term(surface, "Словоформа")
    lemma_form = _normalize_term(lemma, "Лемма")
    with INDEX_WRITE_LOCK:
        if session.scalar(select(LexiconOverride).where(LexiconOverride.surface_form == surface_form)):
            raise Conflict(f"Правило для словоформы «{surface_form}» уже существует")
        item = LexiconOverride(surface_form=surface_form, lemma=lemma_form, note=(note or "").strip() or None)
        session.add(item)
        reindexed = _apply(session, morph, {surface_form})
    return item, reindexed


def update_override(session: Session, morph: Morphology, item_id: int, changes: dict):
    with INDEX_WRITE_LOCK:
        item = session.get(LexiconOverride, item_id)
        if item is None:
            raise NotFound("Правило не найдено")
        affected = {item.surface_form}
        if "surface_form" in changes:
            surface_form = _normalize_term(changes["surface_form"], "Словоформа")
            clash = session.scalar(select(LexiconOverride).where(
                LexiconOverride.surface_form == surface_form, LexiconOverride.id != item_id))
            if clash:
                raise Conflict(f"Правило для словоформы «{surface_form}» уже существует")
            item.surface_form = surface_form
            affected.add(surface_form)
        if "lemma" in changes:
            item.lemma = _normalize_term(changes["lemma"], "Лемма")
        if "note" in changes:
            item.note = (changes["note"] or "").strip() or None
        reindexed = _apply(session, morph, affected)
    return item, reindexed


def delete_override(session: Session, morph: Morphology, item_id: int) -> int:
    with INDEX_WRITE_LOCK:
        item = session.get(LexiconOverride, item_id)
        if item is None:
            raise NotFound("Правило не найдено")
        form = item.surface_form
        session.delete(item)
        return _apply(session, morph, {form})
