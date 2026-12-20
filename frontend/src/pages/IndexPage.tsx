import { RefreshCw, Search } from "lucide-react";
import { useCallback, useEffect, useState, type FormEvent } from "react";

import { api } from "../api/client";
import type { IndexStats, Mode, TermLookup } from "../api/types";
import { DocumentViewer } from "../components/DocumentViewer";
import { ConfirmDialog, EmptyState, ProgressBar, Segmented, Spinner, useToast } from "../components/ui";
import { formatDate, formatInt, formatNumber, MODE_LABEL, STATUS_LABEL } from "../lib/format";
import { useJob } from "../lib/hooks";

export function IndexPage({ onChanged }: { onChanged: () => void }) {
  const toast = useToast();
  const [stats, setStats] = useState<IndexStats | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [confirm, setConfirm] = useState(false);
  const load = useCallback(() => api.indexStats().then(setStats).catch((e: Error) => setError(e.message)), []);
  useEffect(() => {
    load();
  }, [load]);
  const rebuild = useJob((job) => {
    toast(job.status === "completed" ? "success" : "error",
      job.status === "completed" ? `Индекс перестроен: ${job.result?.documents ?? 0} документов` : job.error ?? "Ошибка перестроения");
    load();
    onChanged();
  });

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Инвертированный индекс</h1>
          <p className="muted">Два независимых индекса: по нормализованным словоформам и по леммам. Для каждого терма хранятся документы, частота и позиции.</p>
        </div>
        <button type="button" className="button" disabled={rebuild.running} onClick={() => setConfirm(true)}>
          <RefreshCw size={16} /> Переиндексировать коллекцию
        </button>
      </div>
      {rebuild.running && rebuild.job && <ProgressBar done={rebuild.job.done} total={rebuild.job.total} label="Перестроение индекса" />}
      {error && <p className="form-error" role="alert">{error}</p>}
      {!stats && !error && <Spinner />}
      {stats && (
        <section className="stats-grid" aria-label="Статистика индекса">
          {(["lemma", "surface"] as Mode[]).map((mode) => (
            <div key={mode} className="panel stat-panel">
              <h2 className="panel-title">{mode === "lemma" ? "Индекс лемм" : "Индекс словоформ"}</h2>
              <dl className="stat-list">
                <div><dt>Документов</dt><dd>{formatInt(stats.modes[mode].documents)}</dd></div>
                <div><dt>Уникальных термов</dt><dd>{formatInt(stats.modes[mode].terms)}</dd></div>
                <div><dt>Записей postings</dt><dd>{formatInt(stats.modes[mode].postings)}</dd></div>
                <div><dt>Токенов всего</dt><dd>{formatInt(stats.modes[mode].total_tokens)}</dd></div>
                <div><dt>Средняя длина, токенов</dt><dd>{formatNumber(stats.modes[mode].avg_tokens, 1)}</dd></div>
              </dl>
            </div>
          ))}
          <div className="panel stat-panel">
            <h2 className="panel-title">Коллекция</h2>
            <dl className="stat-list">
              <div><dt>Документов всего</dt><dd>{formatInt(stats.documents_total)}</dd></div>
              {Object.entries(stats.documents_by_status).map(([status, count]) => (
                <div key={status}><dt>{STATUS_LABEL[status as keyof typeof STATUS_LABEL]}</dt><dd>{formatInt(count ?? 0)}</dd></div>
              ))}
              <div><dt>Версия индекса</dt><dd>{stats.generation}</dd></div>
              <div><dt>Обновлён</dt><dd>{formatDate(stats.updated_at)}</dd></div>
            </dl>
          </div>
        </section>
      )}
      <TermExplorer />
      {confirm && (
        <ConfirmDialog title="Полная переиндексация" confirmLabel="Перестроить"
          message="Индексы словоформ и лемм будут построены заново для всех документов коллекции в одной транзакции. До завершения поиск использует прежний индекс."
          onCancel={() => setConfirm(false)}
          onConfirm={async () => {
            setConfirm(false);
            try {
              rebuild.start(await api.rebuildIndex());
            } catch (e) {
              toast("error", (e as Error).message);
            }
          }} />
      )}
    </div>
  );
}

function TermExplorer() {
  const [input, setInput] = useState("документами");
  const [mode, setMode] = useState<Mode>("lemma");
  const [request, setRequest] = useState({ q: "документами", mode: "lemma" as Mode });
  const [data, setData] = useState<TermLookup | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [viewing, setViewing] = useState<number | null>(null);

  useEffect(() => {
    if (!request.q.trim()) return;
    api.lookupTerm(request.q, request.mode).then((r) => { setData(r); setError(null); }).catch((e: Error) => setError(e.message));
  }, [request]);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    setRequest({ q: input, mode });
  };

  return (
    <section className="panel" aria-labelledby="term-title">
      <h2 id="term-title" className="panel-title">Поиск терма</h2>
      <form className="inline-form" onSubmit={submit}>
        <div className="search-input-wrap grow">
          <Search size={16} className="search-icon" aria-hidden="true" />
          <input className="input search-input small" value={input} maxLength={100} onChange={(e) => setInput(e.target.value)} aria-label="Слово" />
        </div>
        <Segmented<Mode> label="Индекс" value={mode} onChange={(m) => { setMode(m); setRequest({ q: input, mode: m }); }}
          options={[{ value: "lemma", label: MODE_LABEL.lemma }, { value: "surface", label: MODE_LABEL.surface }]} />
        <button type="submit" className="button primary">Показать</button>
      </form>
      {error && <p className="form-error" role="alert">{error}</p>}
      {data && (
        <>
          <div className="term-summary">
            {data.term ? (
              <>
                <span>Слово «{data.input}» → терм <strong className="term-chip">{data.term}</strong></span>
                <span>df = <strong>{data.df}</strong></span>
                <span>Σ tf = <strong>{data.total_tf}</strong></span>
              </>
            ) : <span className="muted">В строке нет слова для поиска.</span>}
          </div>
          {data.similar.length > 0 && (
            <div className="terms-line">
              <span className="muted">Похожие термы:</span>
              {data.similar.map((s) => (
                <button key={s.term} type="button" className="term-chip as-button" onClick={() => { setInput(s.term); setRequest({ q: s.term, mode: data.mode }); }}>
                  {s.term} <span className="term-df">{s.df}</span>
                </button>
              ))}
            </div>
          )}
          {data.term && data.postings.length === 0 && <EmptyState title="Терм отсутствует в индексе" />}
          {data.postings.length > 0 && (
            <table className="table">
              <thead>
                <tr><th>Документ</th><th className="num">tf</th><th>Позиции токенов</th></tr>
              </thead>
              <tbody>
                {data.postings.map((p) => (
                  <tr key={p.document_id}>
                    <td><button type="button" className="link-button" onClick={() => setViewing(p.document_id)}>{p.title}</button></td>
                    <td className="num">{p.tf}</td>
                    <td className="mono">{p.positions.join(", ")}{p.positions_total > p.positions.length && ` … (ещё ${p.positions_total - p.positions.length})`}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {data.df > data.postings.length && <p className="muted small">Показаны первые {data.postings.length} из {data.df} документов.</p>}
          <p className="muted small">Позиции нумеруются с нуля: сначала токены названия, затем, после пропуска одной позиции, токены текста.</p>
        </>
      )}
      {viewing !== null && <DocumentViewer documentId={viewing} query={request.q} mode={request.mode} onClose={() => setViewing(null)} />}
    </section>
  );
}
