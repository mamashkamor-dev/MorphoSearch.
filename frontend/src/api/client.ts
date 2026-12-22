import type {
  Dataset,
  DocumentDetail,
  DocumentList,
  DictionaryInfo,
  ExplainResponse,
  HistoryItem,
  ImportResult,
  IndexStats,
  Job,
  Mode,
  Operator,
  Override,
  Ranking,
  Run,
  RunListItem,
  SearchRequest,
  SearchResponse,
  TermLookup,
  TokenAnalysis,
} from "./types";

export class ApiError extends Error {
  constructor(public status: number, message: string, public details: string[] = []) {
    super(message);
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const token = localStorage.getItem("morphosearch_auth");
  const headers = new Headers(init.headers);
  if (token) headers.set("Authorization", `Bearer ${token}`);
  init = { ...init, headers };
  let response: Response;
  try {
    response = await fetch(`/api${path}`, init);
  } catch (error) {
    if ((error as Error).name === "AbortError") throw error;
    throw new ApiError(0, "Сервер недоступен. Проверьте, что приложение запущено.");
  }
  const text = await response.text();
  const body = text ? safeJson(text) : null;
  if (!response.ok) {
    const detail = body && typeof body.detail === "string" ? body.detail : `Ошибка ${response.status}`;
    throw new ApiError(response.status, detail, Array.isArray(body?.errors) ? body.errors : []);
  }
  return body as T;
}

function safeJson(text: string) {
  try {
    return JSON.parse(text);
  } catch {
    return null;
  }
}

function json(method: string, payload: unknown, signal?: AbortSignal): RequestInit {
  return { method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(payload), signal };
}

function query(params: Record<string, string | number | undefined | null>) {
  const search = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== null && value !== "") search.set(key, String(value));
  }
  const text = search.toString();
  return text ? `?${text}` : "";
}

export const api = {
  login: (username: string, password: string) =>
    request<{ token: string; username: string }>("/auth/login", json("POST", { username, password })),
  me: () => request<{ username: string }>("/auth/me"),
  logout: () => request<{ status: string }>("/auth/logout", { method: "POST" }),

  health: () => request<{ documents: number; demo_seeded: boolean; active_jobs: { id: string; kind: string; done: number; total: number }[] }>("/health"),

  search: (payload: SearchRequest, signal?: AbortSignal) => request<SearchResponse>("/search", json("POST", payload, signal)),
  explain: (payload: { query: string; mode: Mode; ranking: Ranking; operator: Operator; document_id: number }) =>
    request<ExplainResponse>("/search/explain", json("POST", payload)),

  highlight: (payload: { query: string; mode: Mode; document_id: number }) =>
    request<{ document_id: number; terms: string[]; title_highlights: [number, number][]; body_highlights: [number, number][] }>(
      "/search/highlight",
      json("POST", payload),
    ),

  documents: (params: { q?: string; category?: string; status?: string; file_type?: string; page: number; page_size: number; sort: string }, signal?: AbortSignal) =>
    request<DocumentList>(`/documents${query(params)}`, { signal }),
  document: (id: number) => request<DocumentDetail>(`/documents/${id}`),
  updateDocument: (id: number, changes: Partial<DocumentDetail>) => request<DocumentDetail>(`/documents/${id}`, json("PATCH", changes)),
  deleteDocument: (id: number) => request<{ deleted: number }>(`/documents/${id}`, { method: "DELETE" }),
  reindexDocument: (id: number) => request<DocumentDetail>(`/documents/${id}/reindex`, { method: "POST" }),
  bulkDelete: (ids: number[]) => request<{ deleted: number }>("/documents/bulk-delete", json("POST", { ids })),
  bulkReindex: (ids: number[]) =>
    request<{ reindexed: number; errors: { id: number; title: string; message: string }[] }>("/documents/bulk-reindex", json("POST", { ids })),
  importFiles: (files: File[], defaults: Record<string, string>) => {
    const form = new FormData();
    files.forEach((file) => form.append("files", file, file.name));
    Object.entries(defaults).forEach(([key, value]) => value.trim() && form.append(key, value.trim()));
    return request<{ results: ImportResult[] }>("/documents/import", { method: "POST", body: form });
  },
  seedDemo: () => request<Job>("/documents/seed-demo", { method: "POST" }),

  indexStats: () => request<IndexStats>("/index/stats"),
  lookupTerm: (q: string, mode: Mode) => request<TermLookup>(`/index/terms${query({ q, mode })}`),
  rebuildIndex: () => request<Job>("/index/rebuild", { method: "POST" }),
  job: (id: string) => request<Job>(`/jobs/${id}`),

  analyze: (text: string) => request<{ tokens: TokenAnalysis[]; dictionary: DictionaryInfo }>("/morphology/analyze", json("POST", { text })),
  overrides: (q?: string) => request<Override[]>(`/dictionary/overrides${query({ q })}`),
  createOverride: (payload: { surface_form: string; lemma: string; note?: string }) =>
    request<{ item: Override; reindexed_documents: number }>("/dictionary/overrides", json("POST", payload)),
  updateOverride: (id: number, payload: Partial<Override>) =>
    request<{ item: Override; reindexed_documents: number }>(`/dictionary/overrides/${id}`, json("PATCH", payload)),
  deleteOverride: (id: number) => request<{ reindexed_documents: number }>(`/dictionary/overrides/${id}`, { method: "DELETE" }),

  history: () => request<HistoryItem[]>("/history"),
  clearHistory: () => request<{ deleted: number }>("/history", { method: "DELETE" }),
  deleteHistoryItem: (id: number) => request<{ deleted: number }>(`/history/${id}`, { method: "DELETE" }),

  datasets: () => request<Dataset[]>("/evaluation/datasets"),
  runs: () => request<RunListItem[]>("/evaluation/runs"),
  run: (id: number) => request<Run>(`/evaluation/runs/${id}`),
  startRun: (payload: { kind: "quality" | "performance"; profile?: "quick" | "full"; repetitions?: number; warmup?: number }) =>
    request<{ run: RunListItem; job: Job }>("/evaluation/runs", json("POST", payload)),
  exportUrl: (id: number) => `/api/evaluation/runs/${id}/export`,
};
