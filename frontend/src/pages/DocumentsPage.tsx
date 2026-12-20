import { Eye, FilePlus2, Pencil, RefreshCw, Trash2, Upload } from "lucide-react";
import { useCallback, useEffect, useRef, useState, type DragEvent, type FormEvent } from "react";

import { api } from "../api/client";
import type { DocumentDetail, DocumentList, DocumentSummary, ImportResult } from "../api/types";
import { DocumentViewer } from "../components/DocumentViewer";
import { ConfirmDialog, EmptyState, Modal, Pagination, ProgressBar, Spinner, StatusBadge, useToast } from "../components/ui";
import { formatDate, formatInt, NOT_SET, plural, STATUS_LABEL } from "../lib/format";
import { useDebounced, useJob } from "../lib/hooks";

const PAGE_SIZE = 25;
const ACCEPT = ".txt,.docx,.pdf,.csv,.json";
const MAX_FILE_MB = 20;
const UPLOAD_BATCH_BYTES = 90 * 1024 * 1024;

type Confirm = { title: string; message: string; label: string; action: () => Promise<void> } | null;

export function DocumentsPage({ onChanged }: { onChanged: () => void }) {
  const toast = useToast();
  const [filters, setFilters] = useState({ q: "", category: "", status: "", file_type: "", sort: "updated" });
  const [page, setPage] = useState(1);
  const [data, setData] = useState<DocumentList | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [viewing, setViewing] = useState<number | null>(null);
  const [editing, setEditing] = useState<DocumentDetail | null>(null);
  const [confirm, setConfirm] = useState<Confirm>(null);
  const [busy, setBusy] = useState(false);
  const debouncedQ = useDebounced(filters.q);
  const { category, status, file_type, sort } = filters;

  const load = useCallback(async () => {
    try {
      setData(await api.documents({ category, status, file_type, sort, q: debouncedQ, page, page_size: PAGE_SIZE }));
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    }
  }, [debouncedQ, category, status, file_type, sort, page]);

  useEffect(() => {
    load();
  }, [load]);

  const refresh = () => {
    load();
    onChanged();
  };

  const seedJob = useJob((job) => {
    if (job.status === "completed") toast("success", `Демонстрационная коллекция: добавлено ${job.result?.imported ?? 0}`);
    else toast("error", job.error ?? "Не удалось загрузить коллекцию");
    refresh();
  });

  const setFilter = (key: keyof typeof filters, value: string) => {
    setFilters((f) => ({ ...f, [key]: value }));
    setPage(1);
    setSelected(new Set());
  };

  const run = async (action: () => Promise<void>) => {
    setBusy(true);
    try {
      await action();
    } catch (e) {
      toast("error", (e as Error).message);
    } finally {
      setBusy(false);
      refresh();
    }
  };

  const ids = [...selected];
  const allOnPage = data?.items.length ? data.items.every((d) => selected.has(d.id)) : false;

  const toggleAll = () => {
    const next = new Set(selected);
    data?.items.forEach((d) => (allOnPage ? next.delete(d.id) : next.add(d.id)));
    setSelected(next);
  };

  const askDelete = (docs: { id: number; title: string }[]) => setConfirm({
    title: "Удаление документов",
    message: docs.length === 1
      ? `Документ «${docs[0].title}» будет удалён вместе с его записями в индексе. Действие нельзя отменить.`
      : `Будет удалено ${docs.length} ${plural(docs.length, "документ", "документа", "документов")} вместе с записями в индексе. Действие нельзя отменить.`,
    label: "Удалить",
    action: async () => {
      const result = docs.length === 1 ? await api.deleteDocument(docs[0].id) : await api.bulkDelete(docs.map((d) => d.id));
      toast("success", `Удалено: ${result.deleted}`);
      setSelected(new Set());
    },
  });

  const reindexSelected = () => run(async () => {
    const result = await api.bulkReindex(ids);
    toast(result.errors.length ? "error" : "success",
      `Переиндексировано: ${result.reindexed}${result.errors.length ? `, ошибок: ${result.errors.length} (${result.errors[0].message})` : ""}`);
  });

  const openEditor = async (doc: DocumentSummary) => {
    try {
      setEditing(await api.document(doc.id));
    } catch (e) {
      toast("error", (e as Error).message);
    }
  };

  return (
    <div className="page">
      <div className="page-header">
        <div>
          <h1>Документы</h1>
          <p className="muted">Коллекция, по которой выполняется поиск. Изменения сразу отражаются в индексе.</p>
        </div>
        <button type="button" className="button" disabled={seedJob.running} onClick={async () => {
          try {
            seedJob.start(await api.seedDemo());
          } catch (e) {
            toast("error", (e as Error).message);
          }
        }}>
          <FilePlus2 size={16} /> Загрузить демонстрационную коллекцию
        </button>
      </div>
      {seedJob.running && seedJob.job && <ProgressBar done={seedJob.job.done} total={seedJob.job.total} label="Демонстрационная коллекция" />}

      <ImportPanel onImported={refresh} />

      <div className="toolbar">
        <input type="search" className="input" placeholder="Название или автор" value={filters.q} aria-label="Поиск по названию или автору"
          onChange={(e) => setFilter("q", e.target.value)} />
        <select className="input" value={filters.category} onChange={(e) => setFilter("category", e.target.value)} aria-label="Категория">
          <option value="">Все категории</option>
          {data?.categories.map((c) => <option key={c} value={c}>{c}</option>)}
        </select>
        <select className="input" value={filters.status} onChange={(e) => setFilter("status", e.target.value)} aria-label="Статус">
          <option value="">Все статусы</option>
          {Object.entries(STATUS_LABEL).map(([value, label]) => <option key={value} value={value}>{label}</option>)}
        </select>
        <select className="input" value={filters.file_type} onChange={(e) => setFilter("file_type", e.target.value)} aria-label="Тип файла">
          <option value="">Все типы</option>
          {["txt", "docx", "pdf", "csv", "json"].map((t) => <option key={t} value={t}>{t.toUpperCase()}</option>)}
        </select>
        <select className="input" value={filters.sort} onChange={(e) => setFilter("sort", e.target.value)} aria-label="Сортировка">
          <option value="updated">Сначала изменённые</option>
          <option value="title">По названию</option>
          <option value="year">По году</option>
          <option value="category">По категории</option>
          <option value="status">По статусу</option>
        </select>
        <div className="toolbar-spacer" />
        {selected.size > 0 && (
          <div className="bulk-actions">
            <span className="muted">Выбрано: {selected.size}</span>
            <button type="button" className="button" disabled={busy} onClick={reindexSelected}><RefreshCw size={16} /> Переиндексировать</button>
            <button type="button" className="button danger" disabled={busy}
              onClick={() => askDelete(ids.map((id) => ({ id, title: data?.items.find((d) => d.id === id)?.title ?? String(id) })))}>
              <Trash2 size={16} /> Удалить
            </button>
          </div>
        )}
      </div>

      {error && <p className="form-error" role="alert">{error}</p>}
      {!data && !error && <div className="center-pad"><Spinner /></div>}
      {data && data.total === 0 && <EmptyState title="Документы не найдены">Измените условия отбора или загрузите файлы.</EmptyState>}
      {data && data.total > 0 && (
        <div className="table-wrap">
          <table className="table documents-table">
            <thead>
              <tr>
                <th className="check"><input type="checkbox" checked={allOnPage} onChange={toggleAll} aria-label="Выбрать все на странице" /></th>
                <th>Название</th>
                <th>Категория</th>
                <th>Автор</th>
                <th className="num">Год</th>
                <th>Тип</th>
                <th>Статус</th>
                <th>Обновлён</th>
                <th className="actions-col"><span className="visually-hidden">Действия</span></th>
              </tr>
            </thead>
            <tbody>
              {data.items.map((doc) => (
                <tr key={doc.id} className={selected.has(doc.id) ? "selected" : ""}>
                  <td className="check">
                    <input type="checkbox" checked={selected.has(doc.id)} aria-label={`Выбрать «${doc.title}»`} onChange={() => {
                      const next = new Set(selected);
                      next.has(doc.id) ? next.delete(doc.id) : next.add(doc.id);
                      setSelected(next);
                    }} />
                  </td>
                  <td className="title-cell">
                    <button type="button" className="link-button strong" onClick={() => setViewing(doc.id)}>{doc.title}</button>
                    {doc.error_message && <div className="cell-error">{doc.error_message}</div>}
                  </td>
                  <td>{doc.category}</td>
                  <td className={doc.author ? "" : "muted"}>{doc.author ?? NOT_SET}</td>
                  <td className={doc.publication_year ? "num" : "num nowrap muted"}>{doc.publication_year ?? NOT_SET}</td>
                  <td>{doc.file_type.toUpperCase()}</td>
                  <td><StatusBadge status={doc.index_status} title={doc.error_message} /></td>
                  <td className="nowrap">{formatDate(doc.updated_at)}</td>
                  <td className="actions-col">
                    <button type="button" className="icon-button" title="Просмотр" aria-label={`Просмотр «${doc.title}»`} onClick={() => setViewing(doc.id)}><Eye size={16} /></button>
                    <button type="button" className="icon-button" title="Редактировать" aria-label={`Редактировать «${doc.title}»`} onClick={() => openEditor(doc)}><Pencil size={16} /></button>
                    <button type="button" className="icon-button" title={doc.index_status === "error" ? "Повторить обработку" : "Переиндексировать"} aria-label={`Переиндексировать «${doc.title}»`}
                      disabled={busy} onClick={() => run(async () => {
                        await api.reindexDocument(doc.id);
                        toast("success", `«${doc.title}» переиндексирован`);
                      })}><RefreshCw size={16} /></button>
                    <button type="button" className="icon-button danger" title="Удалить" aria-label={`Удалить «${doc.title}»`} onClick={() => askDelete([doc])}><Trash2 size={16} /></button>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <div className="table-footer">
            <span className="muted">Всего: {formatInt(data.total)}</span>
            <Pagination page={page} pageSize={PAGE_SIZE} total={data.total} onPage={setPage} />
          </div>
        </div>
      )}

      {viewing !== null && <DocumentViewer documentId={viewing} onClose={() => setViewing(null)} />}
      {editing && <EditDialog doc={editing} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); refresh(); }} />}
      {confirm && (
        <ConfirmDialog title={confirm.title} message={confirm.message} confirmLabel={confirm.label} danger
          onCancel={() => setConfirm(null)}
          onConfirm={() => {
            const action = confirm.action;
            setConfirm(null);
            run(action);
          }} />
      )}
    </div>
  );
}

interface FileState {
  name: string;
  status: "queued" | "uploading" | ImportResult["status"];
  message: string;
  records?: ImportResult[];
}

function ImportPanel({ onImported }: { onImported: () => void }) {
  const [defaults, setDefaults] = useState({ category: "", author: "", year: "", source_name: "" });
  const [files, setFiles] = useState<FileState[]>([]);
  const [dragging, setDragging] = useState(false);
  const [uploading, setUploading] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  const upload = async (list: File[]) => {
    if (!list.length || uploading) return;
    const states: FileState[] = list.map((f) => ({
      name: f.name,
      status: f.size > MAX_FILE_MB * 1024 * 1024 ? "error" : "queued",
      message: f.size > MAX_FILE_MB * 1024 * 1024 ? `Файл больше ${MAX_FILE_MB} МБ` : "В очереди",
    }));
    setFiles(states);
    setUploading(true);
    const valid = list.map((file, index) => ({ file, index })).filter(({ index }) => states[index].status === "queued");
    const batches: { file: File; index: number }[][] = [];
    let current: { file: File; index: number }[] = [];
    let size = 0;
    for (const item of valid) {
      if (current.length && (size + item.file.size > UPLOAD_BATCH_BYTES || current.length >= 10)) {
        batches.push(current);
        current = [];
        size = 0;
      }
      current.push(item);
      size += item.file.size;
    }
    if (current.length) batches.push(current);

    for (const batch of batches) {
      setFiles((prev) => prev.map((f, i) => (batch.some((b) => b.index === i) ? { ...f, status: "uploading", message: "Обработка…" } : f)));
      try {
        const { results } = await api.importFiles(batch.map((b) => b.file), defaults);
        setFiles((prev) => prev.map((f, i) => {
          const position = batch.findIndex((b) => b.index === i);
          if (position < 0) return f;
          const result = results[position];
          return { ...f, status: result.status, message: result.message, records: result.records };
        }));
      } catch (e) {
        setFiles((prev) => prev.map((f, i) => (batch.some((b) => b.index === i) ? { ...f, status: "error", message: (e as Error).message } : f)));
      }
      onImported();
    }
    setUploading(false);
  };

  const onDrop = (event: DragEvent) => {
    event.preventDefault();
    setDragging(false);
    upload(Array.from(event.dataTransfer.files));
  };

  const yearInvalid = defaults.year !== "" && !/^\d{4}$/.test(defaults.year);

  return (
    <section className="panel import-panel" aria-labelledby="import-title">
      <h2 id="import-title" className="panel-title">Импорт</h2>
      <div className="import-grid">
        <div
          className={dragging ? "dropzone dragging" : "dropzone"}
          onDragOver={(e) => { e.preventDefault(); setDragging(true); }}
          onDragLeave={() => setDragging(false)}
          onDrop={onDrop}
        >
          <Upload size={22} aria-hidden="true" />
          <p>Перетащите файлы сюда или</p>
          <button type="button" className="button primary" disabled={uploading || yearInvalid} onClick={() => inputRef.current?.click()}>Выбрать файлы</button>
          <input ref={inputRef} type="file" multiple accept={ACCEPT} hidden onChange={(e) => {
            upload(Array.from(e.target.files ?? []));
            e.target.value = "";
          }} />
          <p className="muted small">TXT (UTF-8 или Windows-1251), DOCX, PDF с текстовым слоем, CSV и JSON с полями title, text, category, year, author, source. До {MAX_FILE_MB} МБ на файл.</p>
        </div>
        <fieldset className="import-defaults">
          <legend>Метаданные по умолчанию</legend>
          <label>Категория<input className="input" value={defaults.category} maxLength={120} onChange={(e) => setDefaults({ ...defaults, category: e.target.value })} placeholder="Без категории" /></label>
          <label>Автор<input className="input" value={defaults.author} maxLength={255} onChange={(e) => setDefaults({ ...defaults, author: e.target.value })} /></label>
          <label>Год<input className="input" value={defaults.year} inputMode="numeric" onChange={(e) => setDefaults({ ...defaults, year: e.target.value })} aria-invalid={yearInvalid} /></label>
          <label>Источник<input className="input" value={defaults.source_name} maxLength={255} onChange={(e) => setDefaults({ ...defaults, source_name: e.target.value })} /></label>
          {yearInvalid && <p className="form-error">Год — четыре цифры</p>}
        </fieldset>
      </div>
      {files.length > 0 && (
        <ul className="import-results">
          {files.map((file, index) => (
            <li key={`${file.name}-${index}`} className={`import-item import-${file.status}`}>
              <span className="import-name">{file.name}</span>
              <span className="import-status">{importLabel(file.status)}</span>
              <span className="import-message">{file.message}</span>
              {file.records && file.records.length > 0 && (
                <ul className="import-records">
                  {file.records.map((r) => <li key={r.file}><span className="import-status">{importLabel(r.status)}</span> {r.file}: {r.message}</li>)}
                </ul>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}

function importLabel(status: FileState["status"]) {
  return { queued: "В очереди", uploading: "Обработка", imported: "Добавлен", duplicate: "Дубликат", error: "Ошибка" }[status];
}

function EditDialog({ doc, onClose, onSaved }: { doc: DocumentDetail; onClose: () => void; onSaved: () => void }) {
  const toast = useToast();
  const [form, setForm] = useState({
    title: doc.title,
    category: doc.category,
    author: doc.author ?? "",
    publication_year: doc.publication_year ? String(doc.publication_year) : "",
    source_name: doc.source_name ?? "",
    body: doc.body,
  });
  const [error, setError] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    if (form.publication_year && !/^\d{4}$/.test(form.publication_year)) {
      setError("Год — четыре цифры или пустое поле");
      return;
    }
    const changes: Partial<DocumentDetail> = {};
    if (form.title !== doc.title) changes.title = form.title;
    if (form.category !== doc.category) changes.category = form.category;
    if (form.author !== (doc.author ?? "")) changes.author = form.author;
    if (form.source_name !== (doc.source_name ?? "")) changes.source_name = form.source_name;
    const year = form.publication_year ? Number(form.publication_year) : null;
    if (year !== doc.publication_year) changes.publication_year = year;
    if (form.body !== doc.body) changes.body = form.body;
    if (!Object.keys(changes).length) {
      onClose();
      return;
    }
    setSaving(true);
    try {
      await api.updateDocument(doc.id, changes);
      toast("success", changes.title !== undefined || changes.body !== undefined ? "Сохранено, документ переиндексирован" : "Метаданные сохранены");
      onSaved();
    } catch (e) {
      setError((e as Error).message);
    } finally {
      setSaving(false);
    }
  };

  return (
    <Modal title="Редактирование документа" onClose={onClose} wide footer={
      <>
        <button type="button" className="button" onClick={onClose}>Отмена</button>
        <button type="submit" form="edit-form" className="button primary" disabled={saving}>{saving ? "Сохранение…" : "Сохранить"}</button>
      </>
    }>
      <form id="edit-form" className="form-grid" onSubmit={submit}>
        <label className="span-2">Название<input className="input" required maxLength={500} value={form.title} onChange={(e) => setForm({ ...form, title: e.target.value })} /></label>
        <label>Категория<input className="input" maxLength={120} value={form.category} onChange={(e) => setForm({ ...form, category: e.target.value })} /></label>
        <label>Автор<input className="input" maxLength={255} value={form.author} onChange={(e) => setForm({ ...form, author: e.target.value })} placeholder={NOT_SET} /></label>
        <label>Год публикации<input className="input" inputMode="numeric" value={form.publication_year} onChange={(e) => setForm({ ...form, publication_year: e.target.value })} placeholder={NOT_SET} /></label>
        <label>Источник<input className="input" maxLength={255} value={form.source_name} onChange={(e) => setForm({ ...form, source_name: e.target.value })} /></label>
        <label className="span-2">Текст<textarea className="input textarea" value={form.body} onChange={(e) => setForm({ ...form, body: e.target.value })} rows={12} /></label>
        <p className="muted small span-2">Изменение названия или текста перестраивает индекс документа; категория, автор, год и источник влияют только на фильтры.</p>
        {error && <p className="form-error span-2" role="alert">{error}</p>}
      </form>
    </Modal>
  );
}
