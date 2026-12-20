export type Mode = "surface" | "lemma";
export type Ranking = "bm25" | "tfidf";
export type Operator = "and" | "or";
export type SortKey = "relevance" | "date" | "title";
export type FacetField = "category" | "file_type" | "year" | "author";
export type Range = [number, number];
export type Filters = Partial<Record<FacetField, string[]>>;

export interface SearchRequest {
  query: string;
  mode: Mode;
  ranking: Ranking;
  operator: Operator;
  filters: Filters;
  page: number;
  page_size: number;
  sort: SortKey;
  record_history?: boolean;
}

export interface SearchResult {
  id: number;
  title: string;
  title_highlights: Range[];
  snippet: string;
  highlights: Range[];
  snippet_cut_start: boolean;
  snippet_cut_end: boolean;
  score: number | null;
  matched_terms: string[];
  category: string;
  author: string | null;
  year: number | null;
  file_type: string;
  source_name: string | null;
  updated_at: string;
}

export interface FacetValue {
  value: string;
  count: number;
  selected: boolean;
}

export interface SearchResponse {
  query: string;
  terms: { term: string; df: number }[];
  mode: Mode;
  ranking: Ranking;
  operator: Operator;
  total: number;
  page: number;
  page_size: number;
  sort: SortKey;
  elapsed_ms: number;
  results: SearchResult[];
  facets: Record<FacetField, FacetValue[]>;
}

export interface ExplainTerm {
  term: string;
  query_tf: number;
  tf: number;
  df: number;
  idf: number;
  weight: number;
  query_weight: number;
  contribution: number;
}

export interface ExplainResponse {
  document_id: number;
  title: string;
  mode: Mode;
  ranking: Ranking;
  matched: boolean;
  score: number | null;
  documents: number;
  avgdl: number;
  doc_length: number | null;
  doc_norm: number | null;
  query_norm: number | null;
  terms: ExplainTerm[];
  k1: number;
  b: number;
}

export type IndexStatus = "pending" | "indexing" | "ready" | "error";

export interface DocumentSummary {
  id: number;
  title: string;
  author: string | null;
  category: string;
  publication_year: number | null;
  source_name: string | null;
  file_type: string;
  index_status: IndexStatus;
  error_message: string | null;
  created_at: string;
  updated_at: string;
}

export interface DocumentDetail extends DocumentSummary {
  body: string;
  external_key: string | null;
}

export interface DocumentList {
  total: number;
  page: number;
  page_size: number;
  items: DocumentSummary[];
  categories: string[];
}

export interface ImportResult {
  file: string;
  status: "imported" | "duplicate" | "error";
  message: string;
  document_id: number | null;
  title: string | null;
  records: ImportResult[];
}

export interface Job {
  id: string;
  kind: string;
  status: "running" | "completed" | "failed";
  done: number;
  total: number;
  message: string;
  result: Record<string, unknown> | null;
  error: string | null;
  started_at: string;
  finished_at: string | null;
}

export interface ModeStats {
  documents: number;
  terms: number;
  postings: number;
  total_tokens: number;
  avg_tokens: number;
}

export interface IndexStats {
  generation: number;
  updated_at: string | null;
  modes: Record<Mode, ModeStats>;
  documents_total: number;
  documents_by_status: Partial<Record<IndexStatus, number>>;
}

export interface TermLookup {
  input: string;
  mode: Mode;
  term: string | null;
  df: number;
  total_tf: number;
  postings: { document_id: number; title: string; tf: number; positions: number[]; positions_total: number }[];
  similar: { term: string; df: number }[];
}

export interface ParseInfo {
  normal_form: string;
  tag: string;
  tag_ru: string;
  pos: string | null;
  score: number;
  method: "dictionary" | "predicted" | "latin" | "number" | "punctuation" | "unknown";
}

export interface TokenAnalysis {
  token: string;
  start: number;
  end: number;
  normalized: string;
  lemma: string;
  override: string | null;
  known: boolean;
  parses: ParseInfo[];
}

export interface DictionaryInfo {
  resource: string;
  pymorphy3_version: string;
  dictionary_package: string;
  dictionary_version: string;
  source_revision: string | null;
  source_lexemes_count: number | null;
  compiled_at: string | null;
  overrides_count: number;
  cache: { hits: number; misses: number; size: number; max_size: number };
}

export interface Override {
  id: number;
  surface_form: string;
  lemma: string;
  note: string | null;
  created_at: string;
  updated_at: string;
}

export interface HistoryItem {
  id: number;
  query: string;
  mode: Mode;
  ranking: Ranking;
  operator: Operator;
  filters_json: Filters;
  result_count: number;
  elapsed_ms: number;
  created_at: string;
}

export interface Dataset {
  id: string;
  title: string;
  queries: number;
  judgments: number;
  relevant_judgments: number;
  indexed_documents: number;
}

export interface RunListItem {
  id: number;
  kind: "quality" | "performance";
  dataset_id: string;
  status: "running" | "completed" | "failed";
  settings_json: Record<string, unknown>;
  error_message: string | null;
  created_at: string;
  finished_at: string | null;
}

export interface QualitySummary {
  mode: Mode;
  ranking: Ranking;
  queries: number;
  precision_at_10: number;
  recall_at_10: number;
  mrr_at_10: number;
  ndcg_at_10: number;
  zero_results_rate: number;
}

export interface QualityByQuery {
  query_id: string;
  query: string;
  mode: Mode;
  ranking: Ranking;
  precision_at_10: number;
  recall_at_10: number;
  rr_at_10: number;
  ndcg_at_10: number;
  relevant_total: number;
  retrieved_count: number;
}

export interface PerfSummary {
  corpus_size: number;
  mode: Mode;
  ranking: Ranking;
  runs: number;
  index_build_ms: number;
  mean_ms: number;
  p50_ms: number;
  p95_ms: number;
  terms: number;
  postings: number;
  avg_tokens: number;
  total_tokens: number;
}

export interface QualityResult {
  dataset: Dataset & { corpus_checksum: string };
  parameters: Record<string, unknown>;
  summary: QualitySummary[];
  by_query: QualityByQuery[];
}

export interface PerfResult {
  summary: PerfSummary[];
  corpora: { corpus_size: number; seed: number; index_build_ms: Record<Mode, number>; tfidf_norms_ms: number }[];
  queries: { id: string; query: string }[];
  method: Record<string, string | number>;
}

export interface Run extends RunListItem {
  environment_json: Record<string, unknown> | null;
  result_json: QualityResult | PerfResult | null;
}
