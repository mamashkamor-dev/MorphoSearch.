from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.api.deps import get_session, morphology
from app.schemas import AnalyzeRequest, AnalyzeResponse, OverrideChange, OverrideIn, OverrideOut, OverridePatch
from app.services import dictionary as dictionary_service
from app.services.morphology import Morphology

router = APIRouter(tags=["Морфология и словари"])


@router.post("/morphology/analyze", response_model=AnalyzeResponse, summary="Морфологический разбор")
def analyze(request: AnalyzeRequest, session: Session = Depends(get_session), morph: Morphology = Depends(morphology)):
    info = {**morph.dictionary_info(), "overrides_count": dictionary_service.count_overrides(session),
            "cache": morph.cache_info()}
    return {"tokens": morph.analyze(request.text), "dictionary": info}


@router.get("/dictionary/overrides", response_model=list[OverrideOut], summary="Пользовательские правила")
def list_overrides(q: str | None = Query(None, max_length=100), session: Session = Depends(get_session)):
    return dictionary_service.list_overrides(session, q)


@router.post("/dictionary/overrides", response_model=OverrideChange, status_code=201, summary="Добавить правило")
def create_override(payload: OverrideIn, session: Session = Depends(get_session),
                    morph: Morphology = Depends(morphology)):
    item, reindexed = dictionary_service.create_override(session, morph, payload.surface_form, payload.lemma,
                                                         payload.note)
    return {"item": item, "reindexed_documents": reindexed}


@router.patch("/dictionary/overrides/{item_id}", response_model=OverrideChange, summary="Изменить правило")
def update_override(item_id: int, payload: OverridePatch, session: Session = Depends(get_session),
                    morph: Morphology = Depends(morphology)):
    item, reindexed = dictionary_service.update_override(session, morph, item_id,
                                                         payload.model_dump(exclude_unset=True))
    return {"item": item, "reindexed_documents": reindexed}


@router.delete("/dictionary/overrides/{item_id}", response_model=OverrideChange, summary="Удалить правило")
def delete_override(item_id: int, session: Session = Depends(get_session), morph: Morphology = Depends(morphology)):
    return {"item": None, "reindexed_documents": dictionary_service.delete_override(session, morph, item_id)}
