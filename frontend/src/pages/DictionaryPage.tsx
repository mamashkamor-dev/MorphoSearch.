import { ChevronDown, ChevronRight, Pencil, Plus, Trash2 } from "lucide-react";
import { Fragment, useCallback, useEffect, useState, type FormEvent } from "react";

import { api } from "../api/client";
import type { DictionaryInfo, Override, TokenAnalysis } from "../api/types";
import { ConfirmDialog, EmptyState, Modal, Spinner, useToast } from "../components/ui";
import { formatDate, formatInt } from "../lib/format";
import { useDebounced } from "../lib/hooks";

const METHOD_LABEL: Record<string, string> = {
  dictionary: "словарь",
  predicted: "предсказание",
  latin: "латиница",
  number: "число",
  punctuation: "знак",
  unknown: "неизвестно",
};

export function DictionaryPage({ onChanged }: { onChanged: () => void }) {
  const [info, setInfo] = useState<DictionaryInfo | null>(null);
  const [overridesVersion, setOverridesVersion] = useState(0);
  const changed = () => {
    setOverridesVersion((v) => v + 1);
    onChanged();
  };
  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Словари</h1>
          <p className="muted">Морфологический разбор по словарю OpenCorpora и пользовательские правила «словоформа → лемма».</p>
        </div>
      </div>
      <div className="dictionary-layout">
        <AnalyzePanel onInfo={setInfo} refreshKey={overridesVersion} />
        <DictionaryCard info={info} />
      </div>
      <OverridesPanel onChanged={changed} />
    </div>
  );
}

function DictionaryCard({ info }: { info: DictionaryInfo | null }) {
  return (
    <section className="panel dictionary-card" aria-labelledby="dict-title">
      <h2 id="dict-title" className="panel-title">Словарный ресурс</h2>
      {!info ? <p className="muted small">Сведения появятся после первого разбора.</p> : (
        <dl className="meta-grid">
          <dt>Ресурс</dt><dd>{info.resource}, ревизия {info.source_revision ?? "—"}</dd>
          <dt>Пакет</dt><dd>{info.dictionary_package} {info.dictionary_version}</dd>
          <dt>Анализатор</dt><dd>pymorphy3 {info.pymorphy3_version}</dd>
          <dt>Лексем в источнике</dt><dd>{info.source_lexemes_count ? formatInt(info.source_lexemes_count) : "—"}</dd>
          <dt>Сборка словаря</dt><dd>{info.compiled_at ? formatDate(info.compiled_at) : "—"}</dd>
          <dt>Правил пользователя</dt><dd>{info.overrides_count}</dd>
          <dt>Кэш разборов</dt><dd>{formatInt(info.cache.size)} из {formatInt(info.cache.max_size)}, попаданий {formatInt(info.cache.hits)}</dd>
        </dl>
      )}
    </section>
  );
}

function AnalyzePanel({ onInfo, refreshKey }: { onInfo: (info: DictionaryInfo) => void; refreshKey: number }) {
  const [text, setText] = useState("Стали документами");
  const [submitted, setSubmitted] = useState("Стали документами");
  const [tokens, setTokens] = useState<TokenAnalysis[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [open, setOpen] = useState<Set<number>>(new Set());

  useEffect(() => {
    if (!submitted.trim()) return;
    api.analyze(submitted)
      .then((r) => {
        setTokens(r.tokens);
        onInfo(r.dictionary);
        setError(null);
      })
      .catch((e: Error) => setError(e.message));
  }, [submitted, refreshKey, onInfo]);

  const toggle = (index: number) => {
    const next = new Set(open);
    next.has(index) ? next.delete(index) : next.add(index);
    setOpen(next);
  };

  return (
    <section className="panel" aria-labelledby="analyze-title">
      <h2 id="analyze-title" className="panel-title">Разбор слова или фразы</h2>
      <form className="inline-form" onSubmit={(e) => { e.preventDefault(); setSubmitted(text); setOpen(new Set()); }}>
        <input className="input grow" value={text} maxLength={500} onChange={(e) => setText(e.target.value)} aria-label="Слово или фраза для разбора" />
        <button type="submit" className="button primary">Разобрать</button>
      </form>
      {error && <p className="form-error" role="alert">{error}</p>}
      {tokens && tokens.length === 0 && <p className="muted">В тексте нет слов для разбора.</p>}
      {tokens && tokens.length > 0 && (
        <table className="table analysis-table">
          <thead>
            <tr>
              <th className="expander"><span className="visually-hidden">Альтернативы</span></th>
              <th>Токен</th>
              <th>Нормализация</th>
              <th>Лемма для индекса</th>
              <th>Часть речи и признаки</th>
              <th className="num">Оценка</th>
              <th>Источник</th>
            </tr>
          </thead>
          <tbody>
            {tokens.map((token, index) => {
              const best = token.parses[0];
              return (
                <Fragment key={`${token.start}-${token.token}`}>
                  <tr>
                    <td className="expander">
                      {token.parses.length > 1 && (
                        <button type="button" className="icon-button" aria-expanded={open.has(index)} onClick={() => toggle(index)}
                          aria-label={`Альтернативные разборы слова «${token.token}»: ${token.parses.length - 1}`}>
                          {open.has(index) ? <ChevronDown size={16} /> : <ChevronRight size={16} />}
                        </button>
                      )}
                    </td>
                    <td><strong>{token.token}</strong></td>
                    <td>{token.normalized}</td>
                    <td>
                      {token.lemma}
                      {token.override && <span className="tag tag-accent" title="Применено пользовательское правило">правило</span>}
                    </td>
                    <td>{best?.tag_ru}</td>
                    <td className="num">{best ? best.score.toFixed(3) : "—"}</td>
                    <td>
                      <span className={token.known ? "tag" : "tag tag-warn"}>{token.known ? "словарный" : METHOD_LABEL[best?.method ?? "unknown"]}</span>
                      {token.parses.length > 1 && <span className="muted small"> +{token.parses.length - 1}</span>}
                    </td>
                  </tr>
                  {open.has(index) && token.parses.slice(1).map((p, i) => (
                    <tr key={i} className="alt-row">
                      <td />
                      <td className="muted">вариант {i + 2}</td>
                      <td />
                      <td>{p.normal_form}</td>
                      <td>{p.tag_ru}</td>
                      <td className="num">{p.score.toFixed(3)}</td>
                      <td><span className="tag">{METHOD_LABEL[p.method]}</span></td>
                    </tr>
                  ))}
                </Fragment>
              );
            })}
          </tbody>
        </table>
      )}
      <p className="muted small">
        Для индекса выбирается разбор с наибольшей оценкой анализатора; контекст предложения не учитывается. «Предсказание» — разбор
        неизвестного словарю слова по его окончанию.
      </p>
    </section>
  );
}

function OverridesPanel({ onChanged }: { onChanged: () => void }) {
  const toast = useToast();
  const [items, setItems] = useState<Override[] | null>(null);
  const [filter, setFilter] = useState("");
  const [form, setForm] = useState({ surface_form: "", lemma: "", note: "" });
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [editing, setEditing] = useState<Override | null>(null);
  const [deleting, setDeleting] = useState<Override | null>(null);
  const debounced = useDebounced(filter);

  const load = useCallback(() => {
    api.overrides(debounced).then(setItems).catch((e: Error) => setError(e.message));
  }, [debounced]);
  useEffect(load, [load]);

  const report = (verb: string, count: number) => {
    toast("success", `${verb}. Переиндексировано документов: ${count}`);
    load();
    onChanged();
  };

  const create = async (event: FormEvent) => {
    event.preventDefault();
    setSaving(true);
    setError(null);
    try {
      const result = await api.createOverride({ ...form, note: form.note || undefined });
      setForm({ surface_form: "", lemma: "", note: "" });
      report(`Правило «${result.item.surface_form} → ${result.item.lemma}» добавлено`, result.reindexed_documents);
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <section className="panel" aria-labelledby="overrides-title">
      <div className="panel-head">
        <h2 id="overrides-title" className="panel-title">Пользовательский словарь</h2>
        <input type="search" className="input" placeholder="Поиск по правилам" value={filter} onChange={(e) => setFilter(e.target.value)} aria-label="Поиск по правилам" />
      </div>
      <form className="override-form" onSubmit={create}>
        <label>Словоформа<input className="input" required maxLength={100} value={form.surface_form} onChange={(e) => setForm({ ...form, surface_form: e.target.value })} placeholder="стали" /></label>
        <label>Лемма<input className="input" required maxLength={100} value={form.lemma} onChange={(e) => setForm({ ...form, lemma: e.target.value })} placeholder="сталь" /></label>
        <label className="grow">Комментарий<input className="input" maxLength={500} value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} placeholder="Например: технические тексты о материалах" /></label>
        <button type="submit" className="button primary" disabled={saving}><Plus size={16} /> {saving ? "Применение…" : "Добавить правило"}</button>
      </form>
      {error && <p className="form-error" role="alert">{error}</p>}
      <p className="muted small">Правило заменяет лемму словоформы при индексации и при обработке запроса. Документы, содержащие словоформу, переиндексируются сразу.</p>
      {!items && <Spinner />}
      {items && items.length === 0 && <EmptyState title={filter ? "Правила не найдены" : "Правил пока нет"} />}
      {items && items.length > 0 && (
        <table className="table">
          <thead>
            <tr><th>Словоформа</th><th>Лемма</th><th>Комментарий</th><th>Изменено</th><th className="actions-col"><span className="visually-hidden">Действия</span></th></tr>
          </thead>
          <tbody>
            {items.map((item) => (
              <tr key={item.id}>
                <td><strong>{item.surface_form}</strong></td>
                <td>{item.lemma}</td>
                <td className={item.note ? "" : "muted"}>{item.note ?? "—"}</td>
                <td className="nowrap">{formatDate(item.updated_at)}</td>
                <td className="actions-col">
                  <button type="button" className="icon-button" aria-label={`Изменить правило ${item.surface_form}`} onClick={() => setEditing(item)}><Pencil size={16} /></button>
                  <button type="button" className="icon-button danger" aria-label={`Удалить правило ${item.surface_form}`} onClick={() => setDeleting(item)}><Trash2 size={16} /></button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {editing && <EditOverride item={editing} onClose={() => setEditing(null)} onSaved={(count) => { setEditing(null); report("Правило изменено", count); }} />}
      {deleting && (
        <ConfirmDialog title="Удаление правила" confirmLabel="Удалить" danger
          message={`Правило «${deleting.surface_form} → ${deleting.lemma}» будет удалено, для словоформы восстановится словарный разбор. Затронутые документы будут переиндексированы.`}
          onCancel={() => setDeleting(null)}
          onConfirm={async () => {
            const item = deleting;
            setDeleting(null);
            try {
              report("Правило удалено", (await api.deleteOverride(item.id)).reindexed_documents);
            } catch (e) {
              toast("error", (e as Error).message);
            }
          }} />
      )}
    </section>
  );
}

function EditOverride({ item, onClose, onSaved }: { item: Override; onClose: () => void; onSaved: (count: number) => void }) {
  const [form, setForm] = useState({ surface_form: item.surface_form, lemma: item.lemma, note: item.note ?? "" });
  const [error, setError] = useState<string | null>(null);
  const submit = async (event: FormEvent) => {
    event.preventDefault();
    try {
      onSaved((await api.updateOverride(item.id, form)).reindexed_documents);
    } catch (e) {
      setError((e as Error).message);
    }
  };
  return (
    <Modal title="Изменение правила" onClose={onClose} footer={
      <>
        <button type="button" className="button" onClick={onClose}>Отмена</button>
        <button type="submit" form="override-edit" className="button primary">Сохранить</button>
      </>
    }>
      <form id="override-edit" className="form-grid" onSubmit={submit}>
        <label>Словоформа<input className="input" required value={form.surface_form} onChange={(e) => setForm({ ...form, surface_form: e.target.value })} /></label>
        <label>Лемма<input className="input" required value={form.lemma} onChange={(e) => setForm({ ...form, lemma: e.target.value })} /></label>
        <label className="span-2">Комментарий<input className="input" value={form.note} onChange={(e) => setForm({ ...form, note: e.target.value })} /></label>
        {error && <p className="form-error span-2" role="alert">{error}</p>}
      </form>
    </Modal>
  );
}
