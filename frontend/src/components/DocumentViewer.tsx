import { useEffect, useRef, useState } from "react";

import { api } from "../api/client";
import type { DocumentDetail, Mode, Range } from "../api/types";
import { formatDate, NOT_SET } from "../lib/format";
import { Drawer, Highlighted, Spinner, StatusBadge } from "./ui";

interface Props {
  documentId: number;
  query?: string;
  mode?: Mode;
  onClose: () => void;
}

export function DocumentViewer({ documentId, query, mode = "lemma", onClose }: Props) {
  const [doc, setDoc] = useState<DocumentDetail | null>(null);
  const [marks, setMarks] = useState<{ title: Range[]; body: Range[]; terms: string[] }>({ title: [], body: [], terms: [] });
  const [error, setError] = useState<string | null>(null);
  const textRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    let cancelled = false;
    setDoc(null);
    setError(null);
    const load = async () => {
      try {
        const detail = await api.document(documentId);
        const highlight = query?.trim() ? await api.highlight({ query, mode, document_id: documentId }) : null;
        if (cancelled) return;
        setDoc(detail);
        setMarks({ title: highlight?.title_highlights ?? [], body: highlight?.body_highlights ?? [], terms: highlight?.terms ?? [] });
      } catch (e) {
        if (!cancelled) setError((e as Error).message);
      }
    };
    load();
    return () => {
      cancelled = true;
    };
  }, [documentId, query, mode]);

  const jumpToFirst = () => textRef.current?.querySelector("mark")?.scrollIntoView({ block: "center", behavior: "smooth" });

  return (
    <Drawer title="Просмотр документа" onClose={onClose}>
      {error && <p className="form-error" role="alert">{error}</p>}
      {!doc && !error && <div className="center-pad"><Spinner /></div>}
      {doc && (
        <article className="viewer">
          <h3 className="viewer-title"><Highlighted text={doc.title} ranges={marks.title} /></h3>
          <dl className="meta-grid">
            <dt>Категория</dt><dd>{doc.category}</dd>
            <dt>Автор</dt><dd>{doc.author ?? NOT_SET}</dd>
            <dt>Год</dt><dd>{doc.publication_year ?? NOT_SET}</dd>
            <dt>Тип</dt><dd>{doc.file_type.toUpperCase()}</dd>
            <dt>Источник</dt><dd>{doc.source_name ?? NOT_SET}</dd>
            <dt>Статус</dt><dd><StatusBadge status={doc.index_status} title={doc.error_message} /></dd>
            <dt>Обновлён</dt><dd>{formatDate(doc.updated_at)}</dd>
          </dl>
          {query?.trim() && (
            <div className="viewer-matches">
              <span>
                Совпадений в тексте: <strong>{marks.body.length}</strong>, в названии: <strong>{marks.title.length}</strong>
                {marks.terms.length > 0 && <> · термы: {marks.terms.join(", ")}</>}
              </span>
              {marks.body.length > 0 && <button type="button" className="link-button" onClick={jumpToFirst}>К первому совпадению</button>}
            </div>
          )}
          {doc.error_message && <p className="form-error">{doc.error_message}</p>}
          <div className="viewer-text" ref={textRef}>
            {doc.body ? <Highlighted text={doc.body} ranges={marks.body} /> : <p className="muted">Текст не извлечён.</p>}
          </div>
        </article>
      )}
    </Drawer>
  );
}
