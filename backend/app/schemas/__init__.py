from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

Mode = Literal["surface", "lemma"]
Ranking = Literal["bm25", "tfidf"]
Operator = Literal["and", "or"]
FacetField = Literal["category", "file_type", "year", "author"]


class SearchRequest(BaseModel):
    query: str = Field("", max_length=500)
    mode: Mode = "lemma"
    ranking: Ranking = "bm25"
    operator: Operator = "or"
    filters: dict[FacetField, list[str | int | None]] = Field(default_factory=dict)
    page: int = Field(1, ge=1, le=10_000)
    page_size: int = Field(20, ge=1, le=100)
    sort: Literal["relevance", "date", "title"] = "relevance"
    record_history: bool = True

    @field_validator("filters")
    @classmethod
    def limit_filter_values(cls, value: dict) -> dict:
        if any(len(v) > 50 for v in value.values()):
            raise ValueError("Слишком много значений фильтра")
        return value


class QueryTerm(BaseModel):
    term: str
    df: int


class SearchResult(BaseModel):
    id: int
    title: str
    title_highlights: list[tuple[int, int]]
    snippet: str
    highlights: list[tuple[int, int]]
    snippet_cut_start: bool
    snippet_cut_end: bool
    score: float | None
    matched_terms: list[str]
    category: str
    author: str | None
    year: int | None
    file_type: str
    source_name: str | None
    updated_at: datetime


class FacetValue(BaseModel):
    value: str
    count: int
    selected: bool


class SearchResponse(BaseModel):
    query: str
    terms: list[QueryTerm]
    mode: Mode
    ranking: Ranking
    operator: Operator
    total: int
    page: int
    page_size: int
    sort: str
    elapsed_ms: float
    results: list[SearchResult]
    facets: dict[str, list[FacetValue]]


class ExplainRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=500)
    mode: Mode = "lemma"
    ranking: Ranking = "bm25"
    operator: Operator = "or"
    document_id: int


class HighlightRequest(BaseModel):
    query: str = Field(..., max_length=500)
    mode: Mode = "lemma"
    document_id: int


class HighlightResponse(BaseModel):
    document_id: int
    terms: list[str]
    title_highlights: list[tuple[int, int]]
    body_highlights: list[tuple[int, int]]


class ExplainTerm(BaseModel):
    term: str
    query_tf: int
    tf: int
    df: int
    idf: float
    weight: float
    query_weight: float
    contribution: float


class ExplainResponse(BaseModel):
    document_id: int
    title: str
    mode: Mode
    ranking: Ranking
    operator: Operator
    matched: bool
    score: float | None
    documents: int
    avgdl: float
    doc_length: int | None
    doc_norm: float | None
    query_norm: float | None
    terms: list[ExplainTerm]
    k1: float = 1.2
    b: float = 0.75


class DocumentSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    title: str
    author: str | None
    category: str
    publication_year: int | None
    source_name: str | None
    file_type: str
    index_status: str
    error_message: str | None
    created_at: datetime
    updated_at: datetime


class DocumentDetail(DocumentSummary):
    body: str
    external_key: str | None


class DocumentList(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[DocumentSummary]
    categories: list[str]


class DocumentUpdate(BaseModel):
    title: str | None = Field(None, max_length=500)
    body: str | None = Field(None, max_length=5_000_000)
    author: str | None = Field(None, max_length=255)
    category: str | None = Field(None, max_length=120)
    publication_year: int | None = Field(None, ge=1000, le=2100)
    source_name: str | None = Field(None, max_length=255)


class IdList(BaseModel):
    ids: list[int] = Field(..., min_length=1, max_length=1000)


class ImportResultOut(BaseModel):
    file: str
    status: Literal["imported", "duplicate", "error"]
    message: str
    document_id: int | None = None
    title: str | None = None
    records: list["ImportResultOut"] = []


class ImportResponse(BaseModel):
    results: list[ImportResultOut]


class JobOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: str
    kind: str
    status: str
    done: int
    total: int
    message: str
    result: dict | None
    error: str | None
    started_at: datetime
    finished_at: datetime | None


class ModeStats(BaseModel):
    documents: int
    terms: int
    postings: int
    total_tokens: int
    avg_tokens: float


class IndexStats(BaseModel):
    generation: int
    updated_at: datetime | None
    modes: dict[str, ModeStats]
    documents_total: int
    documents_by_status: dict[str, int]


class PostingOut(BaseModel):
    document_id: int
    title: str
    tf: int
    positions: list[int]
    positions_total: int


class TermLookup(BaseModel):
    input: str
    mode: Mode
    term: str | None
    df: int
    total_tf: int
    postings: list[PostingOut]
    similar: list[QueryTerm]


class AnalyzeRequest(BaseModel):
    text: str = Field(..., min_length=1, max_length=500)


class ParseOut(BaseModel):
    normal_form: str
    tag: str
    tag_ru: str
    pos: str | None
    score: float
    method: str


class TokenAnalysis(BaseModel):
    token: str
    start: int
    end: int
    normalized: str
    lemma: str
    override: str | None
    known: bool
    parses: list[ParseOut]


class DictionaryInfo(BaseModel):
    resource: str
    pymorphy3_version: str
    dictionary_package: str
    dictionary_version: str
    source_revision: str | None
    source_lexemes_count: int | None
    compiled_at: str | None
    overrides_count: int
    cache: dict


class AnalyzeResponse(BaseModel):
    tokens: list[TokenAnalysis]
    dictionary: DictionaryInfo


class OverrideIn(BaseModel):
    surface_form: str = Field(..., max_length=100)
    lemma: str = Field(..., max_length=100)
    note: str | None = Field(None, max_length=500)


class OverridePatch(BaseModel):
    surface_form: str | None = Field(None, max_length=100)
    lemma: str | None = Field(None, max_length=100)
    note: str | None = Field(None, max_length=500)


class OverrideOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    surface_form: str
    lemma: str
    note: str | None
    created_at: datetime
    updated_at: datetime


class OverrideChange(BaseModel):
    item: OverrideOut | None
    reindexed_documents: int


class HistoryItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    query: str
    mode: str
    ranking: str
    operator: str
    filters_json: dict
    result_count: int
    elapsed_ms: float
    created_at: datetime


class DatasetOut(BaseModel):
    id: str
    title: str
    queries: int
    judgments: int
    relevant_judgments: int
    indexed_documents: int


class RunRequest(BaseModel):
    kind: Literal["quality", "performance"]
    profile: Literal["quick", "full"] = "quick"
    repetitions: int = Field(5, ge=4, le=50)
    warmup: int = Field(5, ge=0, le=50)


class RunOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: str
    dataset_id: str
    status: str
    settings_json: dict
    environment_json: dict | None
    result_json: dict | None
    error_message: str | None
    created_at: datetime
    finished_at: datetime | None


class RunListItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: int
    kind: str
    dataset_id: str
    status: str
    settings_json: dict
    error_message: str | None
    created_at: datetime
    finished_at: datetime | None


class RunStarted(BaseModel):
    run: RunListItem
    job: JobOut
