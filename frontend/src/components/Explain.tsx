import { useEffect, useState } from "react";

import { api } from "../api/client";
import type { ExplainResponse, Mode, Operator, Ranking } from "../api/types";
import { formatNumber } from "../lib/format";
import { Spinner } from "./ui";

interface Props {
  query: string;
  mode: Mode;
  ranking: Ranking;
  operator: Operator;
  documentId: number;
}

export function ExplainPanel({ query, mode, ranking, operator, documentId }: Props) {
  const [data, setData] = useState<ExplainResponse | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    api.explain({ query, mode, ranking, operator, document_id: documentId })
      .then((result) => !cancelled && setData(result))
      .catch((e: Error) => !cancelled && setError(e.message));
    return () => {
      cancelled = true;
    };
  }, [query, mode, ranking, operator, documentId]);

  if (error) return <p className="form-error">{error}</p>;
  if (!data) return <div className="explain"><Spinner label="Расчёт" /></div>;
  const bm25 = data.ranking === "bm25";

  return (
    <div className="explain">
      <div className="explain-params">
        <span>Алгоритм: <strong>{bm25 ? "BM25" : "TF-IDF, косинусная близость"}</strong></span>
        <span>Балл: <strong>{formatNumber(data.score, 4)}</strong></span>
        <span>N = {data.documents}</span>
        <span>dl = {data.doc_length}</span>
        {bm25 ? (
          <>
            <span>avgdl = {formatNumber(data.avgdl, 2)}</span>
            <span>k1 = {data.k1}, b = {data.b}</span>
          </>
        ) : (
          <>
            <span>‖d‖ = {formatNumber(data.doc_norm, 4)}</span>
            <span>‖q‖ = {formatNumber(data.query_norm, 4)}</span>
          </>
        )}
      </div>
      <table className="table compact">
        <thead>
          <tr>
            <th>Терм</th>
            <th className="num">tf</th>
            <th className="num">df</th>
            <th className="num">IDF</th>
            <th className="num">{bm25 ? "Насыщение tf" : "w(t,d)"}</th>
            {!bm25 && <th className="num">w(t,q)</th>}
            <th className="num">Вклад</th>
          </tr>
        </thead>
        <tbody>
          {data.terms.map((t) => (
            <tr key={t.term} className={t.tf === 0 ? "muted" : ""}>
              <td>{t.term}{t.query_tf > 1 && <span className="muted"> ×{t.query_tf}</span>}</td>
              <td className="num">{t.tf}</td>
              <td className="num">{t.df}</td>
              <td className="num">{formatNumber(t.idf, 4)}</td>
              <td className="num">{formatNumber(t.weight, 4)}</td>
              {!bm25 && <td className="num">{formatNumber(t.query_weight, 4)}</td>}
              <td className="num">{formatNumber(t.contribution, 4)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      <p className="explain-formula">
        {bm25
          ? "Вклад = IDF · tf·(k1+1) / (tf + k1·(1 − b + b·dl/avgdl)),  IDF = ln(1 + (N − df + 0,5)/(df + 0,5))"
          : "Вклад = w(t,d)·w(t,q) / (‖d‖·‖q‖),  w = (1 + ln tf)·(ln((N+1)/(df+1)) + 1); ‖d‖ учитывает все термы документа"}
      </p>
    </div>
  );
}
