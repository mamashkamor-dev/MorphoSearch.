import { ArrowRight, FileSearch, Search, SlidersHorizontal, X } from "lucide-react";
import { useEffect, useMemo, useRef, useState, type FormEvent } from "react";

import { ApiError, api } from "../api/client";
import type { FacetField, Filters, Mode, Operator, Ranking, SearchResponse, SearchResult, SortKey } from "../api/types";
import { DocumentViewer } from "../components/DocumentViewer";
import { ExplainPanel } from "../components/Explain";
import { EmptyState, Highlighted, Pagination, Segmented, Spinner } from "../components/ui";
import { FACET_LABEL, facetValueLabel, formatInt, formatMs, formatNumber, plural, RANKING_LABEL } from "../lib/format";

const PAGE_SIZE = 10;
const FACET_ORDER: FacetField[] = ["category", "file_type", "year", "author"];
const EXAMPLES = [
  { query: "документами", note: "словоформа → лемма «документ»" },
  { query: "транзакцией", note: "в режиме словоформ ничего не найдено" },
  { query: "переобучением моделей", note: "две формы, одна тема" },
  { query: "стали", note: "омоним: «сталь» или «стать»" },
  { query: "резервные копии", note: "пересечение двух категорий" },
  { query: "SQL-инъекций", note: "латиница и дефис" },
];

export interface SearchState {
  query: string;
  mode: Mode;
  ranking: Ranking;
  operator: Operator;
  sort: SortKey;
  page: number;
  filters: Filters;
}

export function stateFromParams(params: URLSearchParams): SearchState {
  let filters: Filters = {};
  try {
    filters = JSON.parse(params.get("f") ?? "{}");
  } catch {
    filters = {};
  }
  return {
    query: params.get("q") ?? "",
    mode: params.get("mode") === "surface" ? "surface" : "lemma",
    ranking: params.get("ranking") === "tfidf" ? "tfidf" : "bm25",
    operator: params.get("op") === "and" ? "and" : "or",
    sort: (["date", "title"].includes(params.get("sort") ?? "") ? params.get("sort") : "relevance") as SortKey,
    page: Math.max(1, Number(params.get("page")) || 1),
    filters,
  };
}

export function paramsFromState(state: SearchState): URLSearchParams {
  const params = new URLSearchParams();
  if (state.query) params.set("q", state.query);
  if (state.mode !== "lemma") params.set("mode", state.mode);
  if (state.ranking !== "bm25") params.set("ranking", state.ranking);
  if (state.operator !== "or") params.set("op", state.operator);
  if (state.sort !== "relevance") params.set("sort", state.sort);
  if (state.page > 1) params.set("page", String(state.page));
  const filters = Object.fromEntries(Object.entries(state.filters).filter(([, v]) => v && v.length));
  if (Object.keys(filters).length) params.set("f", JSON.stringify(filters));
  return params;
}

export function SearchPage({ params, navigate }: { params: URLSearchParams; navigate: (path: string, params?: URLSearchParams) => void }) {
  const state = useMemo(() => stateFromParams(params), [params]);
  const [draft, setDraft] = useState(state.query);
  const [response, setResponse] = useState<SearchResponse | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [openDoc, setOpenDoc] = useState<number | null>(null);
  const [facetsOpen, setFacetsOpen] = useState(false);
  const controller = useRef<AbortController | null>(null);
  const lastRecorded = useRef<string>("");

  useEffect(() => setDraft(state.query), [state.query]);

  useEffect(() => {
    controller.current?.abort();
    const abort = new AbortController();
    controller.current = abort;
    setLoading(true);
    setError(null);
    const key = JSON.stringify(state);
    const record = Boolean(state.query.trim()) && state.page === 1 && lastRecorded.current !== key;
    api
      .search({ ...state, page_size: PAGE_SIZE, record_history: record }, abort.signal)
      .then((result) => {
        if (record) lastRecorded.current = key;
        setResponse(result);
        setLoading(false);
      })
      .catch((e: Error) => {
        if (e.name === "AbortError") return;
        setError(e instanceof ApiError ? e.message : "Не удалось выполнить поиск");
        setLoading(false);
      });
    return () => abort.abort();
  }, [state]);

  const update = (changes: Partial<SearchState>, resetPage = true) => {
    navigate("/search", paramsFromState({ ...state, ...(resetPage ? { page: 1 } : {}), ...changes }));
  };

  const submit = (event: FormEvent) => {
    event.preventDefault();
    update({ query: draft.trim() });
  };

  const toggleFacet = (field: FacetField, value: string) => {
    const current = state.filters[field] ?? [];
    const next = current.includes(value) ? current.filter((v) => v !== value) : [...current, value];
    update({ filters: { ...state.filters, [field]: next } });
  };

  const activeFilters = FACET_ORDER.flatMap((field) => (state.filters[field] ?? []).map((value) => ({ field, value })));
  const hasQuery = Boolean(state.query.trim());
  const idle = !hasQuery && activeFilters.length === 0;
  const collectionSize = response?.facets.category.reduce((sum, f) => sum + f.count, 0) ?? 0;

  return (
    <div className="search-page">
      <form className="search-bar" onSubmit={submit} role="search">
        <div className="search-input-wrap">
          <Search size={18} className="search-icon" aria-hidden="true" />
          <input
            className="search-input"
            type="search"
            value={draft}
            maxLength={500}
            onChange={(e) => setDraft(e.target.value)}
            placeholder="Например: оптимизация запросов к базам данных"
            aria-label="Поисковый запрос"
            autoFocus
          />
        </div>
        <button type="submit" className="button primary search-submit">Найти</button>
        <div className="search-options">
          <Segmented<Mode> label="Морфология" value={state.mode} onChange={(mode) => update({ mode })} options={[
            { value: "lemma", label: "С морфологией", hint: "Документ и запрос приводятся к леммам" },
            { value: "surface", label: "По словоформам", hint: "Только совпадение нормализованных словоформ" },
          ]} />
          <Segmented<Ranking> label="Ранжирование" value={state.ranking} onChange={(ranking) => update({ ranking })} options={[
            { value: "bm25", label: "BM25" },
            { value: "tfidf", label: "TF-IDF" },
          ]} />
          <Segmented<Operator> label="Сочетание слов" value={state.operator} onChange={(operator) => update({ operator })} options={[
            { value: "or", label: "Любое слово", hint: "Объединение списков документов (OR)" },
            { value: "and", label: "Все слова", hint: "Пересечение списков документов (AND)" },
          ]} />
          <button type="button" className="button facets-toggle" onClick={() => setFacetsOpen((v) => !v)} aria-expanded={facetsOpen}>
            <SlidersHorizontal size={16} /> Фильтры{activeFilters.length > 0 && ` (${activeFilters.length})`}
          </button>
        </div>
      </form>

      <div className="search-layout">
        <aside className={facetsOpen ? "facets open" : "facets"} aria-label="Фильтры">
          {response && FACET_ORDER.map((field) => (
            <FacetGroup key={field} field={field} values={response.facets[field]} onToggle={toggleFacet} />
          ))}
          {!response && <Spinner />}
        </aside>

        <section className="results" aria-live="polite" aria-busy={loading}>
          {idle ? (
            <Intro collectionSize={collectionSize} onExample={(query) => update({ query })} />
          ) : (
            <>
              <div className="results-header">
                <div className="results-summary">
                  {response && (
                    <>
                      <strong>{hasQuery ? "Найдено" : "Документов"}: {formatInt(response.total)}</strong>
                      <span className="muted"> · {formatMs(response.elapsed_ms)} на сервере</span>
                      {loading && <span className="updating"><Spinner label="Обновление" /> обновление…</span>}
                    </>
                  )}
                </div>
                <label className="sort">
                  <span>Сортировка</span>
                  <select value={hasQuery ? state.sort : state.sort === "relevance" ? "date" : state.sort} onChange={(e) => update({ sort: e.target.value as SortKey })}>
                    {hasQuery && <option value="relevance">по релевантности</option>}
                    <option value="date">по году, новые</option>
                    <option value="title">по названию</option>
                  </select>
                </label>
              </div>
              {response && hasQuery && response.terms.length > 0 && (
                <div className="terms-line">
                  <span className="muted">Термы запроса:</span>
                  {response.terms.map((t) => (
                    <span key={t.term} className={t.df ? "term-chip" : "term-chip missing"} title={`Документов с термом: ${t.df}`}>
                      {t.term} <span className="term-df">{t.df}</span>
                    </span>
                  ))}
                </div>
              )}
              {activeFilters.length > 0 && (
                <div className="active-filters">
                  {activeFilters.map(({ field, value }) => (
                    <button key={`${field}:${value}`} type="button" className="filter-chip" onClick={() => toggleFacet(field, value)}
                      aria-label={`Убрать фильтр ${FACET_LABEL[field]}: ${facetValueLabel(field, value)}`}>
                      {FACET_LABEL[field]}: {facetValueLabel(field, value)} <X size={14} />
                    </button>
                  ))}
                  <button type="button" className="link-button" onClick={() => update({ filters: {} })}>Сбросить фильтры</button>
                </div>
              )}
              {error && <p className="form-error" role="alert">{error}</p>}
              {!response && !error && <div className="center-pad"><Spinner /></div>}
              {response && response.total === 0 && !loading && (
                <EmptyState title="Ничего не найдено" icon={<FileSearch size={28} />}>
                  {state.mode === "surface" && hasQuery && (
                    <p>В режиме «По словоформам» учитываются только точные формы слов.{" "}
                      <button type="button" className="link-button" onClick={() => update({ mode: "lemma" })}>Искать с морфологией</button></p>
                  )}
                  {state.operator === "and" && <p><button type="button" className="link-button" onClick={() => update({ operator: "or" })}>Искать по любому из слов</button></p>}
                  {activeFilters.length > 0 && <p><button type="button" className="link-button" onClick={() => update({ filters: {} })}>Сбросить фильтры</button></p>}
                </EmptyState>
              )}
              <ol className={loading ? "result-list stale" : "result-list"} start={(state.page - 1) * PAGE_SIZE + 1}>
                {response?.results.map((result) => (
                  <ResultCard key={result.id} result={result} state={state} onOpen={() => setOpenDoc(result.id)} />
                ))}
              </ol>
              {response && <Pagination page={state.page} pageSize={PAGE_SIZE} total={response.total} onPage={(page) => update({ page }, false)} />}
            </>
          )}
        </section>
      </div>
      {openDoc !== null && <DocumentViewer documentId={openDoc} query={state.query} mode={state.mode} onClose={() => setOpenDoc(null)} />}
    </div>
  );
}

function FacetGroup({ field, values, onToggle }: { field: FacetField; values: { value: string; count: number; selected: boolean }[]; onToggle: (field: FacetField, value: string) => void }) {
  if (!values.length) return null;
  return (
    <fieldset className="facet">
      <legend>{FACET_LABEL[field]}</legend>
      <ul>
        {values.map((item) => (
          <li key={item.value}>
            <label className={item.count === 0 && !item.selected ? "facet-item disabled" : "facet-item"}>
              <input type="checkbox" checked={item.selected} disabled={item.count === 0 && !item.selected} onChange={() => onToggle(field, item.value)} />
              <span className="facet-label">{facetValueLabel(field, item.value)}</span>
              <span className="facet-count">{item.count}</span>
            </label>
          </li>
        ))}
      </ul>
    </fieldset>
  );
}

function ResultCard({ result, state, onOpen }: { result: SearchResult; state: SearchState; onOpen: () => void }) {
  const [explain, setExplain] = useState(false);
  const meta = [result.category, result.author, result.year ? String(result.year) : null, result.file_type.toUpperCase()].filter(Boolean);
  return (
    <li className="result-card">
      <div className="result-head">
        <button type="button" className="result-title" onClick={onOpen}>
          <Highlighted text={result.title} ranges={result.title_highlights} />
        </button>
        {result.score !== null && (
          <span className="score" title="Балл не является вероятностью; шкалы BM25 и TF-IDF не сопоставимы">
            {RANKING_LABEL[state.ranking]} {formatNumber(result.score, 3)}
          </span>
        )}
      </div>
      <div className="result-meta">{meta.join(" · ")}</div>
      <p className="snippet">
        {result.snippet_cut_start && "… "}
        <Highlighted text={result.snippet} ranges={result.highlights} />
        {result.snippet_cut_end && " …"}
      </p>
      <div className="result-actions">
        <button type="button" className="link-button" onClick={onOpen}>Открыть документ <ArrowRight size={14} /></button>
        {result.score !== null && (
          <button type="button" className="link-button" aria-expanded={explain} onClick={() => setExplain((v) => !v)}>
            {explain ? "Скрыть расчёт" : "Почему этот результат?"}
          </button>
        )}
        {result.matched_terms.length > 0 && <span className="muted small">Совпали: {result.matched_terms.join(", ")}</span>}
      </div>
      {explain && <ExplainPanel query={state.query} mode={state.mode} ranking={state.ranking} operator={state.operator} documentId={result.id} />}
    </li>
  );
}

function Intro({ collectionSize, onExample }: { collectionSize: number; onExample: (query: string) => void }) {
  return (
    <div className="intro">
      <h1>Поиск по коллекции</h1>
      <p className="muted">
        В коллекции {formatInt(collectionSize)} {plural(collectionSize, "документ", "документа", "документов")}. Запрос и тексты приводятся к
        начальным формам слов по словарю OpenCorpora, результаты упорядочиваются по BM25 или TF-IDF. Фильтры слева можно
        применять и без запроса.
      </p>
      <h2 className="section-title">Примеры запросов</h2>
      <ul className="examples">
        {EXAMPLES.map((example) => (
          <li key={example.query}>
            <button type="button" className="example" onClick={() => onExample(example.query)}>
              <span className="example-query">{example.query}</span>
              <span className="example-note">{example.note}</span>
            </button>
          </li>
        ))}
      </ul>
    </div>
  );
}
