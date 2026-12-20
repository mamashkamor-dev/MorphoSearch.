"""Замеры производительности на синтетике.

Запуск: python -m app.scripts.benchmark [--profile quick|full] [--repetitions 5] [--out /app/evaluation]
"""

import argparse
from pathlib import Path

from app.config import get_settings
from app.db.session import session_scope
from app.services import benchmark, evaluation
from app.services.dictionary import load_overrides
from app.services.morphology import get_morphology


def main() -> None:
    parser = argparse.ArgumentParser(description="Нагрузочные замеры MorphoSearch")
    parser.add_argument("--profile", choices=sorted(benchmark.PROFILES), default="quick")
    parser.add_argument("--repetitions", type=int, default=5, help="повторов каждого из 8 запросов (не меньше 4)")
    parser.add_argument("--warmup", type=int, default=5)
    parser.add_argument("--out", type=Path, default=get_settings().results_dir)
    args = parser.parse_args()
    if args.repetitions < 4:
        parser.error("нужно не меньше 4 повторов, чтобы получить не менее 30 измерений на конфигурацию")
    settings = {"profile": args.profile, "sizes": benchmark.PROFILES[args.profile], "repetitions": args.repetitions,
                "warmup": args.warmup, "seed": benchmark.SEED, "source": "cli"}
    morph = get_morphology()
    with session_scope() as session:
        load_overrides(session, morph)
        run = evaluation.create_run(session, "performance", settings)
        try:
            result = benchmark.run_performance(session, morph, settings,
                                               lambda d, t, m: print(f"\r[{d}/{t}] {m}          ", end="", flush=True))
        except Exception as exc:
            evaluation.finish_run(session, run.id, None, str(exc))
            raise
        evaluation.finish_run(session, run.id, result)
        session.refresh(run)
        print()
        for row in result["summary"]:
            print(f"{row['corpus_size']:>6} {row['mode']:8} {row['ranking']:6} build={row['index_build_ms']:9.1f} ms "
                  f"mean={row['mean_ms']:7.2f} p50={row['p50_ms']:7.2f} p95={row['p95_ms']:7.2f} ms n={row['runs']}")
        for path in evaluation.write_export(run, args.out):
            print(f"Записан файл {path}")


if __name__ == "__main__":
    main()
