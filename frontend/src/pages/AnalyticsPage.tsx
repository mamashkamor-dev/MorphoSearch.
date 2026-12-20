import { Download, Play, Trash2 } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";

import { api } from "../api/client";
import type { Dataset, HistoryItem, PerfResult, QualityResult, Run, RunListItem } from "../api/types";
import { BarChart, CONFIG_COLORS, LineChart } from "../components/charts";
import { ConfirmDialog, EmptyState, ProgressBar, Segmented, Spinner, useToast } from "../components/ui";
import { FACET_LABEL, facetValueLabel, formatDate, formatInt, formatMs, formatNumber, MODE_LABEL, OPERATOR_LABEL, RANKING_LABEL } from "../lib/format";
import { useJob } from "../lib/hooks";
import { paramsFromState } from "./SearchPage";

type Tab = "quality" | "performance" | "history";
const CONFIGS = [["surface", "tfidf"], ["surface", "bm25"], ["lemma", "tfidf"], ["lemma", "bm25"]] as const;
const configName = (mode: string, ranking: string) =>
  `${mode === "lemma" ? "Леммы" : "Словоформы"} + ${ranking === "bm25" ? "BM25" : "TF-IDF"}`;

export function AnalyticsPage({ tab, onTab, navigate }: { tab: Tab; onTab: (tab: Tab) => void; navigate: (path: string, params?: URLSearchParams) => void }) {
  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Аналитика</h1>
          <p className="muted">Эксперименты на изолированных корпусах: качество ранжирования и производительность. Пользовательская коллекция в них не участвует.</p>
        </div>
      </div>
      <Segmented<Tab> label="Раздел аналитики" value={tab} onChange={onTab} options={[
        { value: "quality", label: "Качество поиска" },
        { value: "performance", label: "Производительность" },
        { value: "history", label: "История запросов" },
      ]} />
      <div className="tab-body">
        {tab === "quality" && <ExperimentTab kind="quality" />}
        {tab === "performance" && <ExperimentTab kind="performance" />}
        {tab === "history" && <HistoryTab navigate={navigate} />}
      </div>
    </div>
  );
}

function ExperimentTab({ kind }: { kind: "quality" | "performance" }) {
  const toast = useToast();
  const [runs, setRuns] = useState<RunListItem[] | null>(null);
  const [selectedId, setSelectedId] = useState<number | null>(null);
  const [run, setRun] = useState<Run | null>(null);
  const [dataset, setDataset] = useState<Dataset | null>(null);
  const [profile, setProfile] = useState<"quick" | "full">("quick");
  const [repetitions, setRepetitions] = useState(5);

  const loadRuns = useCallback(async (select?: number) => {
    const list = (await api.runs()).filter((r) => r.kind === kind);
    setRuns(list);
    const target = select ?? list.find((r) => r.status === "completed")?.id ?? list[0]?.id ?? null;
    setSelectedId(target);
  }, [kind]);

  useEffect(() => {
    loadRuns().catch((e: Error) => toast("error", e.message));
    if (kind === "quality") api.datasets().then((d) => setDataset(d[0] ?? null)).catch(() => setDataset(null));
  }, [kind, loadRuns, toast]);

  useEffect(() => {
    if (selectedId === null) {
      setRun(null);
      return;
    }
    api.run(selectedId).then(setRun).catch((e: Error) => toast("error", e.message));
  }, [selectedId, toast]);

  const job = useJob((finished) => {
    toast(finished.status === "completed" ? "success" : "error",
      finished.status === "completed" ? "Эксперимент завершён" : finished.error ?? "Эксперимент завершился ошибкой");
    loadRuns(selectedId ?? undefined);
    if (kind === "quality") api.datasets().then((d) => setDataset(d[0] ?? null));
  });

  const start = async () => {
    try {
      const started = await api.startRun(kind === "quality" ? { kind } : { kind, profile, repetitions, warmup: 5 });
      job.start(started.job);
      await loadRuns(started.run.id);
    } catch (e) {
      toast("error", (e as Error).message);
    }
  };

  return (
    <>
      <section className="panel run-controls">
        {kind === "quality" ? (
          <div className="run-description">
            <h2 className="panel-title">Оценка качества</h2>
            {dataset ? (
              <p className="muted small">
                Корпус «{dataset.title}» ({dataset.id}): {dataset.queries} запросов, {dataset.judgments} оценок релевантности
                (из них {dataset.relevant_judgments} с оценкой ≥ 2). Четыре конфигурации, top-10, оператор OR, без фильтров.
                {dataset.indexed_documents > 0 ? ` В оценочном индексе ${dataset.indexed_documents} документов.` : " Оценочный индекс будет построен при первом запуске."}
              </p>
            ) : <Spinner />}
          </div>
        ) : (
          <div className="run-description">
            <h2 className="panel-title">Нагрузочные замеры</h2>
            <p className="muted small">Синтетические корпуса с фиксированным seed. Быстрый профиль — 100 и 1000 документов (около минуты),
              полный — 100, 1000 и 10 000 (несколько минут). Время поиска измеряется на сервере после прогрева.</p>
            <div className="inline-form">
              <Segmented<"quick" | "full"> label="Профиль" value={profile} onChange={setProfile} options={[
                { value: "quick", label: "Быстрый" },
                { value: "full", label: "Полный" },
              ]} />
              <label className="inline-label">Повторов каждого запроса
                <input className="input narrow" type="number" min={4} max={50} value={repetitions}
                  onChange={(e) => setRepetitions(Math.min(50, Math.max(4, Number(e.target.value) || 4)))} />
              </label>
              <span className="muted small">= {repetitions * 8} измерений на конфигурацию</span>
            </div>
          </div>
        )}
        <button type="button" className="button primary" disabled={job.running} onClick={start}>
          <Play size={16} /> {job.running ? "Выполняется…" : "Запустить"}
        </button>
      </section>
      {job.running && job.job && <ProgressBar done={job.job.done} total={job.job.total} label={job.job.message || "Подготовка"} />}

      {runs && runs.length > 0 && (
        <div className="run-picker">
          <label>Прогон
            <select className="input" value={selectedId ?? ""} onChange={(e) => setSelectedId(Number(e.target.value))}>
              {runs.map((r) => (
                <option key={r.id} value={r.id}>
                  №{r.id} · {formatDate(r.created_at)} · {r.status === "completed" ? "завершён" : r.status === "running" ? "выполняется" : "ошибка"}
                  {r.kind === "performance" ? ` · ${(r.settings_json.profile as string) === "full" ? "полный" : "быстрый"}` : ""}
                </option>
              ))}
            </select>
          </label>
          {run?.status === "completed" && (
            <a className="button" href={api.exportUrl(run.id)} download><Download size={16} /> Экспорт CSV/JSON</a>
          )}
        </div>
      )}
      {runs && runs.length === 0 && !job.running && (
        <EmptyState title="Эксперименты ещё не запускались">Нажмите «Запустить». Результаты сохраняются в базе и доступны после перезапуска.</EmptyState>
      )}
      {run?.status === "failed" && <p className="form-error" role="alert">Прогон завершился ошибкой: {run.error_message}</p>}
      {run?.status === "running" && <p className="muted">Прогон выполняется; результаты появятся после завершения.</p>}
      {run?.status === "completed" && run.result_json && (
        kind === "quality" ? <QualityView run={run} result={run.result_json as QualityResult} /> : <PerformanceView run={run} result={run.result_json as PerfResult} />
      )}
    </>
  );
}

function Conditions({ run }: { run: Run }) {
  const env = (run.environment_json ?? {}) as Record<string, unknown>;
  const memory = env.memory as { total_mb?: number } | null;
  return (
    <dl className="conditions">
      <div><dt>Дата</dt><dd>{formatDate(run.finished_at ?? run.created_at)}</dd></div>
      <div><dt>ОС</dt><dd>{String(env.os ?? "—")}</dd></div>
      <div><dt>CPU</dt><dd>{String(env.cpu_model ?? "не определено")}, ядер: {String(env.cpu_count ?? "—")}</dd></div>
      <div><dt>ОЗУ</dt><dd>{memory?.total_mb ? `${formatInt(memory.total_mb)} МБ` : "не определено"}</dd></div>
      <div><dt>Python / PostgreSQL</dt><dd>{String(env.python ?? "—")} / {String(env.postgresql ?? "—")}</dd></div>
      <div><dt>Правил словаря</dt><dd>{String(env.lexicon_overrides ?? 0)}</dd></div>
    </dl>
  );
}

function QualityView({ run, result }: { run: Run; result: QualityResult }) {
  const [metric, setMetric] = useState<"ndcg_at_10" | "recall_at_10" | "rr_at_10" | "precision_at_10">("ndcg_at_10");
  const byConfig = (mode: string, ranking: string) => result.summary.find((s) => s.mode === mode && s.ranking === ranking);
  const queries = useMemo(() => {
    const map = new Map<string, { id: string; query: string; relevant: number; values: Record<string, number>; retrieved: Record<string, number> }>();
    for (const row of result.by_query) {
      const entry = map.get(row.query_id) ?? { id: row.query_id, query: row.query, relevant: row.relevant_total, values: {}, retrieved: {} };
      entry.values[`${row.mode}/${row.ranking}`] = row[metric];
      entry.retrieved[`${row.mode}/${row.ranking}`] = row.retrieved_count;
      map.set(row.query_id, entry);
    }
    return [...map.values()];
  }, [result, metric]);
  const metrics = [
    ["precision_at_10", "Precision@10"],
    ["recall_at_10", "Recall@10"],
    ["mrr_at_10", "MRR@10"],
    ["ndcg_at_10", "nDCG@10"],
  ] as const;
  const surfaceZero = byConfig("surface", "bm25")?.zero_results_rate ?? 0;

  return (
    <>
      <section className="panel">
        <h2 className="panel-title">Сводные метрики (macro-average по {result.dataset.queries} запросам, {result.dataset.indexed_documents} документов)</h2>
        <div className="quality-grid">
          <table className="table metrics-table">
            <thead>
              <tr>
                <th>Конфигурация</th>
                {metrics.map(([, label]) => <th key={label} className="num">{label}</th>)}
                <th className="num">Без выдачи</th>
              </tr>
            </thead>
            <tbody>
              {CONFIGS.map(([mode, ranking]) => {
                const row = byConfig(mode, ranking);
                return row && (
                  <tr key={`${mode}/${ranking}`}>
                    <td><span className="legend-swatch" style={{ background: CONFIG_COLORS[`${mode}/${ranking}`] }} aria-hidden="true" /> {configName(mode, ranking)}</td>
                    {metrics.map(([key]) => <td key={key} className="num">{formatNumber(row[key], 3)}</td>)}
                    <td className="num">{formatNumber(row.zero_results_rate * 100, 1)} %</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
          <BarChart
            title="Сравнение конфигураций по метрикам качества"
            categories={metrics.map(([, label]) => label)}
            max={1}
            format={(v) => v.toFixed(2)}
            series={CONFIGS.map(([mode, ranking]) => ({
              name: configName(mode, ranking),
              color: CONFIG_COLORS[`${mode}/${ranking}`],
              values: metrics.map(([key]) => byConfig(mode, ranking)?.[key] ?? 0),
            }))}
          />
        </div>
        <p className="muted small">
          Релевантными считаются документы с оценкой ≥ 2 по шкале 0–3. Precision@10 ограничена сверху числом релевантных документов,
          поэтому для запросов с 1–3 релевантными документами она не может превышать 0,1–0,3. Запросы без выдачи учитываются с нулевыми метриками
          (в режиме словоформ таких {formatNumber(surfaceZero * 100, 1)} %).
        </p>
        <Conditions run={run} />
      </section>
      <section className="panel">
        <div className="panel-head">
          <h2 className="panel-title">По запросам</h2>
          <label className="inline-label">Метрика
            <select className="input" value={metric} onChange={(e) => setMetric(e.target.value as typeof metric)}>
              <option value="ndcg_at_10">nDCG@10</option>
              <option value="recall_at_10">Recall@10</option>
              <option value="rr_at_10">RR@10</option>
              <option value="precision_at_10">Precision@10</option>
            </select>
          </label>
        </div>
        <div className="table-wrap">
          <table className="table compact">
            <thead>
              <tr>
                <th>№</th>
                <th>Запрос</th>
                <th className="num">Релевантных</th>
                {CONFIGS.map(([mode, ranking]) => <th key={`${mode}/${ranking}`} className="num">{configName(mode, ranking)}</th>)}
                <th className="num">Δ леммы − словоформы (BM25)</th>
              </tr>
            </thead>
            <tbody>
              {queries.map((q) => {
                const delta = (q.values["lemma/bm25"] ?? 0) - (q.values["surface/bm25"] ?? 0);
                return (
                  <tr key={q.id}>
                    <td className="muted">{q.id}</td>
                    <td>{q.query}</td>
                    <td className="num">{q.relevant}</td>
                    {CONFIGS.map(([mode, ranking]) => {
                      const key = `${mode}/${ranking}`;
                      return <td key={key} className="num" title={`Найдено в top-10: ${q.retrieved[key]}`}>{formatNumber(q.values[key], 3)}{q.retrieved[key] === 0 && <span className="muted"> ∅</span>}</td>;
                    })}
                    <td className={delta > 0 ? "num delta-up" : delta < 0 ? "num delta-down" : "num muted"}>{delta > 0 ? "+" : ""}{formatNumber(delta, 3)}</td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        <p className="muted small">∅ — запрос не вернул ни одного документа.</p>
      </section>
    </>
  );
}

function PerformanceView({ run, result }: { run: Run; result: PerfResult }) {
  const sizes = [...new Set(result.summary.map((s) => s.corpus_size))].sort((a, b) => a - b);
  const pick = (size: number, mode: string, ranking: string) => result.summary.find((s) => s.corpus_size === size && s.mode === mode && s.ranking === ranking);
  const categories = sizes.map((s) => `${formatInt(s)} док.`);
  return (
    <>
      <section className="panel">
        <h2 className="panel-title">Задержка поиска на сервере</h2>
        <div className="charts-row">
          <LineChart title="Медиана времени поиска по размеру корпуса" yLabel="p50, мс" categories={categories} format={(v) => v.toFixed(0)}
            series={CONFIGS.map(([mode, ranking]) => ({ name: configName(mode, ranking), color: CONFIG_COLORS[`${mode}/${ranking}`], values: sizes.map((s) => pick(s, mode, ranking)?.p50_ms ?? 0) }))} />
          <BarChart title="Время построения индекса по режимам" categories={categories} format={(v) => (v >= 1000 ? `${(v / 1000).toFixed(1)} с` : `${v.toFixed(0)} мс`)}
            series={(["surface", "lemma"] as const).map((mode) => ({
              name: mode === "lemma" ? "Индекс лемм" : "Индекс словоформ",
              color: mode === "lemma" ? "#245B78" : "#A9B8C6",
              values: sizes.map((s) => pick(s, mode, "bm25")?.index_build_ms ?? 0),
            }))} />
        </div>
        <div className="table-wrap">
          <table className="table compact">
            <thead>
              <tr>
                <th className="num">Документов</th><th>Режим</th><th>Ранжирование</th><th className="num">Измерений</th>
                <th className="num">Среднее</th><th className="num">p50</th><th className="num">p95</th>
                <th className="num">Построение индекса</th><th className="num">Термов</th><th className="num">Postings</th><th className="num">Ср. длина</th>
              </tr>
            </thead>
            <tbody>
              {result.summary.map((s) => (
                <tr key={`${s.corpus_size}/${s.mode}/${s.ranking}`}>
                  <td className="num">{formatInt(s.corpus_size)}</td>
                  <td>{MODE_LABEL[s.mode]}</td>
                  <td>{RANKING_LABEL[s.ranking]}</td>
                  <td className="num">{s.runs}</td>
                  <td className="num">{formatMs(s.mean_ms)}</td>
                  <td className="num">{formatMs(s.p50_ms)}</td>
                  <td className="num">{formatMs(s.p95_ms)}</td>
                  <td className="num">{formatMs(s.index_build_ms)}</td>
                  <td className="num">{formatInt(s.terms)}</td>
                  <td className="num">{formatInt(s.postings)}</td>
                  <td className="num">{formatNumber(s.avg_tokens, 1)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <p className="muted small">
          Метод: {String(result.method.latency)}; прогрев {String(result.method.warmup_per_configuration)} запросов на конфигурацию;
          квантили — линейная интерполяция (тип 7). Построение индекса: {String(result.method.index_build)}.
          Запросы: {result.queries.map((q) => `«${q.query}»`).join(", ")}.
        </p>
        <Conditions run={run} />
      </section>
    </>
  );
}

function HistoryTab({ navigate }: { navigate: (path: string, params?: URLSearchParams) => void }) {
  const toast = useToast();
  const [items, setItems] = useState<HistoryItem[] | null>(null);
  const [confirm, setConfirm] = useState(false);
  const load = useCallback(() => api.history().then(setItems).catch((e: Error) => toast("error", e.message)), [toast]);
  useEffect(() => {
    load();
  }, [load]);

  const restore = (item: HistoryItem) =>
    navigate("/search", paramsFromState({ query: item.query, mode: item.mode, ranking: item.ranking, operator: item.operator, sort: "relevance", page: 1, filters: item.filters_json }));

  if (!items) return <Spinner />;
  return (
    <section className="panel">
      <div className="panel-head">
        <h2 className="panel-title">История запросов</h2>
        {items.length > 0 && <button type="button" className="button danger" onClick={() => setConfirm(true)}><Trash2 size={16} /> Очистить историю</button>}
      </div>
      {items.length === 0 ? <EmptyState title="История пуста">Здесь появятся запросы, выполненные на экране «Поиск».</EmptyState> : (
        <table className="table">
          <thead>
            <tr><th>Запрос</th><th>Режим</th><th>Алгоритм</th><th>Слова</th><th>Фильтры</th><th className="num">Найдено</th><th className="num">Время</th><th>Дата</th><th className="actions-col" /></tr>
          </thead>
          <tbody>
            {items.map((item) => (
              <tr key={item.id}>
                <td><button type="button" className="link-button strong" onClick={() => restore(item)} title="Повторить с теми же параметрами">{item.query}</button></td>
                <td>{MODE_LABEL[item.mode]}</td>
                <td>{RANKING_LABEL[item.ranking]}</td>
                <td>{OPERATOR_LABEL[item.operator]}</td>
                <td className="small">{Object.entries(item.filters_json).map(([field, values]) =>
                  `${FACET_LABEL[field as keyof typeof FACET_LABEL]}: ${(values ?? []).map((v) => facetValueLabel(field, String(v))).join(", ")}`).join("; ") || "—"}</td>
                <td className="num">{item.result_count}</td>
                <td className="num">{formatMs(item.elapsed_ms)}</td>
                <td className="nowrap">{formatDate(item.created_at)}</td>
                <td className="actions-col">
                  <button type="button" className="icon-button danger" aria-label={`Удалить запись «${item.query}»`}
                    onClick={() => api.deleteHistoryItem(item.id).then(load).catch((e: Error) => toast("error", e.message))}><Trash2 size={16} /></button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {confirm && (
        <ConfirmDialog title="Очистка истории" confirmLabel="Очистить" danger message="Все записи истории запросов будут удалены без возможности восстановления."
          onCancel={() => setConfirm(false)}
          onConfirm={async () => {
            setConfirm(false);
            try {
              await api.clearHistory();
              load();
            } catch (e) {
              toast("error", (e as Error).message);
            }
          }} />
      )}
    </section>
  );
}
