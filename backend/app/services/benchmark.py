# Замеры скорости на сгенерированных документах:
# сколько строится индекс (для каждого режима отдельно) и сколько выполняется поиск.
# Время поиска меряем внутри сервера, без учёта HTTP. Перед замером делаем пару "разогревочных" запросов.

import hashlib
import math
import time
from collections.abc import Callable

from sqlalchemy import text
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from app.models import Document
from app.services import search as search_service
from app.services.indexing import INDEX_WRITE_LOCK, bump_generation, ensure_norms, index_stats, rebuild_scope
from app.services.morphology import MODES, Morphology
from app.services.synthetic import BENCHMARK_QUERIES, generate

PROFILES = {"quick": [100, 1000], "full": [100, 1000, 10000]}
CONFIGURATIONS = [("surface", "tfidf"), ("surface", "bm25"), ("lemma", "tfidf"), ("lemma", "bm25")]
SEED = 20261126


def quantile(values: list[float], q: float) -> float:
    ordered = sorted(values)
    if not ordered:
        return math.nan
    position = (len(ordered) - 1) * q
    low = math.floor(position)
    high = min(low + 1, len(ordered) - 1)
    return ordered[low] + (ordered[high] - ordered[low]) * (position - low)


def scope_name(size: int) -> str:
    return f"bench_{size}"


def clear_scope(session: Session, scope: str) -> None:
    with INDEX_WRITE_LOCK:
        session.execute(text("DELETE FROM documents WHERE dataset_scope = :scope"), {"scope": scope})
        bump_generation(session, [scope])
        session.commit()


def load_corpus(session: Session, scope: str, size: int, seed: int) -> None:
    rows = [
        {"external_key": d["key"], "title": d["title"], "body": d["body"], "category": d["category"],
         "publication_year": d["year"], "author": None, "source_name": "Синтетический нагрузочный корпус",
         "file_type": "txt", "content_hash": hashlib.sha256(d["body"].encode()).hexdigest(),
         "dataset_scope": scope, "index_status": "pending"}
        for d in generate(size, seed)
    ]
    for start in range(0, len(rows), 1000):
        session.execute(pg_insert(Document), rows[start:start + 1000])
    session.commit()
    session.execute(text("ANALYZE documents"))
    session.commit()


def run_performance(session: Session, morph: Morphology, settings: dict,
                    progress: Callable[[int, int, str], None] | None = None) -> dict:
    sizes = settings["sizes"]
    repetitions = settings["repetitions"]
    warmup = settings["warmup"]
    seed = settings.get("seed", SEED)
    summary, raw, corpora = [], [], []
    steps = len(sizes) * (len(MODES) + 1 + len(CONFIGURATIONS))
    step = 0

    def tick(message: str) -> None:
        nonlocal step
        step += 1
        if progress:
            progress(step, steps, message)

    for size in sizes:
        scope = scope_name(size)
        clear_scope(session, scope)
        load_corpus(session, scope, size, seed)
        build_ms = {}
        for mode in MODES:
            morph.set_overrides(morph.overrides)
            with INDEX_WRITE_LOCK:
                started = time.perf_counter_ns()
                rebuild_scope(session, scope, morph, modes=(mode,))
                session.commit()
                build_ms[mode] = (time.perf_counter_ns() - started) / 1e6
            tick(f"{size}: индекс {mode}")
        started = time.perf_counter_ns()
        ensure_norms(session, scope)
        norms_ms = (time.perf_counter_ns() - started) / 1e6
        stats = index_stats(session, scope)["modes"]
        corpora.append({"corpus_size": size, "scope": scope, "seed": seed, "synthetic": True,
                        "index_build_ms": build_ms, "tfidf_norms_ms": norms_ms, "modes": stats})
        tick(f"{size}: нормы TF-IDF")
        for mode, ranking in CONFIGURATIONS:
            for i in range(warmup):
                _, query = BENCHMARK_QUERIES[i % len(BENCHMARK_QUERIES)]
                search_service.search(session, scope, morph, search_service.SearchParams(query, mode, ranking, "or", page_size=10))
            timings = []
            for repetition in range(1, repetitions + 1):
                for query_id, query in BENCHMARK_QUERIES:
                    params = search_service.SearchParams(query, mode, ranking, "or", page_size=10)
                    started = time.perf_counter_ns()
                    search_service.search(session, scope, morph, params)
                    elapsed = (time.perf_counter_ns() - started) / 1e6
                    session.rollback()
                    timings.append(elapsed)
                    raw.append({"corpus_size": size, "mode": mode, "ranking": ranking, "query_id": query_id,
                                "repetition": repetition, "elapsed_ms": elapsed})
            summary.append({
                "corpus_size": size, "mode": mode, "ranking": ranking, "runs": len(timings),
                "index_build_ms": build_ms[mode], "mean_ms": sum(timings) / len(timings),
                "p50_ms": quantile(timings, 0.5), "p95_ms": quantile(timings, 0.95),
                "terms": stats[mode]["terms"], "postings": stats[mode]["postings"],
                "avg_tokens": stats[mode]["avg_tokens"], "total_tokens": stats[mode]["total_tokens"],
            })
            tick(f"{size}: {mode} / {ranking}")
        if not settings.get("keep_corpora"):
            clear_scope(session, scope)
    return {
        "summary": summary,
        "raw": raw,
        "corpora": corpora,
        "queries": [{"id": qid, "query": q} for qid, q in BENCHMARK_QUERIES],
        "method": {
            "latency": "серверное время полного цикла поиска внутри процесса (perf_counter_ns), без HTTP",
            "warmup_per_configuration": warmup,
            "repetitions_per_query": repetitions,
            "quantile": "линейная интерполяция между соседними рангами (тип 7)",
            "index_build": "отдельно для каждого режима, с холодным кэшем морфологии, включая запись в БД и фиксацию транзакции",
        },
    }
