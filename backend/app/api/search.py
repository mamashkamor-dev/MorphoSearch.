from fastapi import APIRouter, Depends
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.api.deps import get_session, morphology
from app.errors import NotFound
from app.models import MAIN_SCOPE, SearchHistory
from app.schemas import (
    ExplainRequest,
    ExplainResponse,
    HighlightRequest,
    HighlightResponse,
    HistoryItem,
    SearchRequest,
    SearchResponse,
)
from app.services import search as search_service
from app.services.morphology import Morphology

router = APIRouter(tags=["Поиск"])


@router.post("/search", response_model=SearchResponse, summary="Поисковая выдача с фасетами")
def search(request: SearchRequest, session: Session = Depends(get_session), morph: Morphology = Depends(morphology)):
    params = search_service.SearchParams(
        query=request.query, mode=request.mode, ranking=request.ranking, operator=request.operator,
        filters={k: v for k, v in request.filters.items()}, page=request.page, page_size=request.page_size,
        sort=request.sort,
    )
    response = search_service.search(session, MAIN_SCOPE, morph, params)
    if request.record_history:
        search_service.record_history(session, MAIN_SCOPE, params, response)
    return response


@router.post("/search/explain", response_model=ExplainResponse, summary="Разложение балла документа")
def explain(request: ExplainRequest, session: Session = Depends(get_session), morph: Morphology = Depends(morphology)):
    return search_service.explain(session, MAIN_SCOPE, morph, request.query, request.mode, request.ranking,
                                  request.operator, request.document_id)


@router.post("/search/highlight", response_model=HighlightResponse, summary="Совпадения в полном тексте документа")
def highlight(request: HighlightRequest, session: Session = Depends(get_session), morph: Morphology = Depends(morphology)):
    return search_service.highlight_document(session, MAIN_SCOPE, morph, request.query, request.mode, request.document_id)


@router.get("/history", response_model=list[HistoryItem], summary="История пользовательских запросов")
def history(limit: int = 100, session: Session = Depends(get_session)):
    limit = max(1, min(limit, 500))
    return session.scalars(
        select(SearchHistory).where(SearchHistory.dataset_scope == MAIN_SCOPE)
        .order_by(SearchHistory.created_at.desc(), SearchHistory.id.desc()).limit(limit)
    ).all()


@router.delete("/history", summary="Очистить историю")
def clear_history(session: Session = Depends(get_session)):
    deleted = session.execute(delete(SearchHistory).where(SearchHistory.dataset_scope == MAIN_SCOPE)).rowcount
    session.commit()
    return {"deleted": deleted}


@router.delete("/history/{item_id}", summary="Удалить запись истории")
def delete_history_item(item_id: int, session: Session = Depends(get_session)):
    item = session.get(SearchHistory, item_id)
    if item is None:
        raise NotFound("Запись истории не найдена")
    session.delete(item)
    session.commit()
    return {"deleted": 1}
