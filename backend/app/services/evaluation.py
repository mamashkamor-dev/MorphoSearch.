# Оценка качества поиска: прогоняем тестовые запросы в 4 конфигурациях
# (словоформы/леммы x TF-IDF/BM25) и сравниваем выдачу с ручной разметкой.
# Документ считаем релевантным, если его оценка >= 2.

import csv
import io
import json
import math
from collections.abc import Callable
from pathlib import Path

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import get_settings
from app.errors import AppError
from app.models import EVAL_SCOPE, BenchmarkRun, Document, EvaluationQuery, RelevanceJudgment, utcnow
from app.services import search as search_service
from app.services.demo import ensure_eval_corpus
from app.services.environment import collect_environment
from app.services.indexing import ensure_norms
from app.services.morphology import Morphology

DATASET_ID = "demo-v1"
K = 10
RELEVANT_GRADE = 2
CONFIGURATIONS = [("surface", "tfidf"), ("surface", "bm25"), ("lemma", "tfidf"), ("lemma", "bm25")]


# P@k — какая доля из первых k результатов релевантна
def precision_at_k(ranked: list[str], grades: dict[str, int], k: int = K) -> float:
    return sum(1 for d in ranked[:k] if grades.get(d, 0) >= RELEVANT_GRADE) / k


# R@k — какую долю всех релевантных документов нашли в первых k
def recall_at_k(ranked: list[str], grades: dict[str, int], k: int = K) -> float:
    relevant = sum(1 for g in grades.values() if g >= RELEVANT_GRADE)
    if relevant == 0:
        return 0.0
    return sum(1 for d in ranked[:k] if grades.get(d, 0) >= RELEVANT_GRADE) / relevant


# RR — 1 / место первого релевантного в топ-10 (среднее по запросам = MRR)
def reciprocal_rank(ranked: list[str], grades: dict[str, int], k: int = K) -> float:
    for position, doc in enumerate(ranked[:k], start=1):
        if grades.get(doc, 0) >= RELEVANT_GRADE:
            return 1 / position
    return 0.0


def dcg(gains: list[int], k: int = K) -> float:
    return sum((2 ** g - 1) / math.log2(i + 1) for i, g in enumerate(gains[:k], start=1))


# nDCG — учитывает и оценку (0-3), и место; DCG делим на IDCG (идеальный порядок)
def ndcg_at_k(ranked: list[str], grades: dict[str, int], k: int = K) -> float:
    ideal = dcg(sorted(grades.values(), reverse=True), k)
    if ideal == 0:
        return 0.0
    return dcg([grades.get(d, 0) for d in ranked[:k]], k) / ideal


def data_dir() -> Path:
    return get_settings().data_dir / "evaluation"


def load_dataset() -> tuple[list[dict], dict[str, dict[str, int]]]:
    queries = json.loads((data_dir() / "queries.json").read_text(encoding="utf-8"))
    qrels: dict[str, dict[str, int]] = {q["id"]: {} for q in queries}
    with (data_dir() / "qrels.csv").open(encoding="utf-8-sig", newline="") as fh:
        for row in csv.DictReader(fh):
            if row["query_id"] not in qrels:
                raise AppError(500, f"qrels.csv ссылается на неизвестный запрос {row['query_id']}")
            qrels[row["query_id"]][row["document_key"]] = int(row["grade"])
    return queries, qrels


def sync_dataset(session: Session) -> tuple[list[dict], dict[str, dict[str, int]]]:
    queries, qrels = load_dataset()
    session.execute(delete(EvaluationQuery).where(EvaluationQuery.dataset_id == DATASET_ID))
    for q in queries:
        item = EvaluationQuery(dataset_id=DATASET_ID, query_key=q["id"], query_text=q["query"],
                               description=q.get("description"))
        session.add(item)
        session.flush()
        session.add_all(RelevanceJudgment(query_id=item.id, document_key=key, grade=grade)
                        for key, grade in qrels[q["id"]].items())
    session.commit()
    return queries, qrels


def dataset_summary(session: Session) -> dict:
    queries, qrels = load_dataset()
    judged = sum(len(v) for v in qrels.values())
    relevant = sum(1 for v in qrels.values() for g in v.values() if g >= RELEVANT_GRADE)
    eval_docs = len(session.scalars(select(Document.id).where(
        Document.dataset_scope == EVAL_SCOPE, Document.index_status == "ready")).all())
    return {
        "id": DATASET_ID,
        "title": "Демонстрационный корпус MorphoSearch",
        "queries": len(queries),
        "judgments": judged,
        "relevant_judgments": relevant,
        "indexed_documents": eval_docs,
    }


def ranked_keys(session: Session, morph: Morphology, query: str, mode: str, ranking: str,
                keys: dict[int, str]) -> list[dict]:
    ranked = search_service.score(session, EVAL_SCOPE, morph, query, mode, ranking, "or")
    ordered = sorted(ranked.scores.items(), key=lambda item: (-item[1].score, item[0]))
    return [{"document_key": keys[doc_id], "score": b.score} for doc_id, b in ordered[:K]]


def run_quality(session: Session, morph: Morphology, run: BenchmarkRun,
                progress: Callable[[int, int, str], None] | None = None) -> dict:
    corpus = ensure_eval_corpus(session, morph, (lambda d, t: progress(d, t, "Загрузка корпуса")) if progress else None)
    queries, qrels = sync_dataset(session)
    ensure_norms(session, EVAL_SCOPE)
    keys = dict(session.execute(select(Document.id, Document.external_key).where(
        Document.dataset_scope == EVAL_SCOPE, Document.index_status == "ready")).all())
    by_query, summary, ranked_runs = [], [], []
    total_steps = len(CONFIGURATIONS) * len(queries)
    step = 0
    for mode, ranking in CONFIGURATIONS:
        rows = []
        for q in queries:
            with search_service.QUERY_GUARD:
                ranked = ranked_keys(session, morph, q["query"], mode, ranking, keys)
            ids = [r["document_key"] for r in ranked]
            grades = qrels[q["id"]]
            row = {
                "query_id": q["id"], "query": q["query"], "mode": mode, "ranking": ranking,
                "precision_at_10": precision_at_k(ids, grades),
                "recall_at_10": recall_at_k(ids, grades),
                "rr_at_10": reciprocal_rank(ids, grades),
                "ndcg_at_10": ndcg_at_k(ids, grades),
                "relevant_total": sum(1 for g in grades.values() if g >= RELEVANT_GRADE),
                "retrieved_count": len(ids),
            }
            rows.append(row)
            ranked_runs.append({"query_id": q["id"], "mode": mode, "ranking": ranking, "results": ranked})
            step += 1
            if progress:
                progress(step, total_steps, f"{mode} / {ranking}")
        n = len(rows)
        summary.append({
            "mode": mode, "ranking": ranking, "queries": n,
            "precision_at_10": sum(r["precision_at_10"] for r in rows) / n,
            "recall_at_10": sum(r["recall_at_10"] for r in rows) / n,
            "mrr_at_10": sum(r["rr_at_10"] for r in rows) / n,
            "ndcg_at_10": sum(r["ndcg_at_10"] for r in rows) / n,
            "zero_results_rate": sum(1 for r in rows if r["retrieved_count"] == 0) / n,
        })
        by_query.extend(rows)
    return {
        "dataset": {**dataset_summary(session), "corpus_checksum": corpus["checksum"]},
        "parameters": {"k": K, "relevant_grade": RELEVANT_GRADE, "operator": "or", "filters": None,
                       "bm25": {"k1": 1.2, "b": 0.75}, "synonyms": False, "field_boosts": False},
        "summary": summary,
        "by_query": by_query,
        "ranked": ranked_runs,
        "qrels": qrels,
    }


def create_run(session: Session, kind: str, settings: dict) -> BenchmarkRun:
    run = BenchmarkRun(kind=kind, dataset_id=DATASET_ID if kind == "quality" else settings.get("profile", "quick"),
                       status="running", settings_json=settings, environment_json=collect_environment(session))
    session.add(run)
    session.commit()
    return run


def finish_run(session: Session, run_id: int, result: dict | None, error: str | None = None) -> None:
    session.rollback()
    run = session.get(BenchmarkRun, run_id)
    run.status = "failed" if error else "completed"
    run.result_json = result
    run.error_message = error
    run.finished_at = utcnow()
    session.commit()


def _csv(rows: list[dict], columns: list[str]) -> bytes:
    buffer = io.StringIO()
    writer = csv.DictWriter(buffer, fieldnames=columns, extrasaction="ignore", lineterminator="\r\n")
    writer.writeheader()
    for row in rows:
        writer.writerow({k: (repr(v) if isinstance(v, float) else v) for k, v in row.items()})
    return ("﻿" + buffer.getvalue()).encode("utf-8")


QUALITY_SUMMARY_COLUMNS = ["mode", "ranking", "queries", "precision_at_10", "recall_at_10", "mrr_at_10",
                           "ndcg_at_10", "zero_results_rate"]
QUALITY_QUERY_COLUMNS = ["query_id", "query", "mode", "ranking", "precision_at_10", "recall_at_10", "rr_at_10",
                         "ndcg_at_10", "relevant_total", "retrieved_count"]
PERF_SUMMARY_COLUMNS = ["corpus_size", "mode", "ranking", "runs", "index_build_ms", "mean_ms", "p50_ms", "p95_ms",
                        "terms", "postings", "avg_tokens", "total_tokens"]
PERF_RAW_COLUMNS = ["corpus_size", "mode", "ranking", "query_id", "repetition", "elapsed_ms"]


def export_files(run: BenchmarkRun) -> dict[str, bytes]:
    if run.status != "completed" or not run.result_json:
        raise AppError(409, "Экспорт доступен только для завершённого прогона")
    result = run.result_json
    environment = {**(run.environment_json or {}), "run_id": run.id, "kind": run.kind,
                   "settings": run.settings_json, "created_at": run.created_at.isoformat(),
                   "finished_at": run.finished_at.isoformat() if run.finished_at else None}
    env_name = "environment_quality.json" if run.kind == "quality" else "environment.json"
    files = {env_name: json.dumps(environment, ensure_ascii=False, indent=2).encode("utf-8")}
    if run.kind == "quality":
        files["quality_summary.csv"] = _csv(result["summary"], QUALITY_SUMMARY_COLUMNS)
        files["quality_by_query.csv"] = _csv(result["by_query"], QUALITY_QUERY_COLUMNS)
        files["ranked_results.json"] = json.dumps(
            {"dataset": result["dataset"], "parameters": result["parameters"], "qrels": result["qrels"],
             "runs": result["ranked"]}, ensure_ascii=False, indent=2).encode("utf-8")
        card = get_settings().data_dir / "demo" / "dataset_card.md"
        if card.is_file():
            files["dataset_card.md"] = card.read_bytes()
    else:
        files["performance_summary.csv"] = _csv(result["summary"], PERF_SUMMARY_COLUMNS)
        files["performance_raw.csv"] = _csv(result["raw"], PERF_RAW_COLUMNS)
        files["performance_corpora.json"] = json.dumps(result["corpora"], ensure_ascii=False, indent=2).encode("utf-8")
    return files


def write_export(run: BenchmarkRun, directory: Path) -> list[Path]:
    directory.mkdir(parents=True, exist_ok=True)
    written = []
    for name, content in export_files(run).items():
        path = directory / name
        path.write_bytes(content)
        written.append(path)
    return written
