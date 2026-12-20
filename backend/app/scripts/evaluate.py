"""Прогон оценки качества, результаты в CSV/JSON.

Запуск: python -m app.scripts.evaluate [--out /app/evaluation]
"""

import argparse
from pathlib import Path

from app.config import get_settings
from app.db.session import session_scope
from app.services import evaluation
from app.services.dictionary import load_overrides
from app.services.morphology import get_morphology


def main() -> None:
    parser = argparse.ArgumentParser(description="Оценка качества поиска на демонстрационном корпусе")
    parser.add_argument("--out", type=Path, default=get_settings().results_dir)
    args = parser.parse_args()
    morph = get_morphology()
    with session_scope() as session:
        load_overrides(session, morph)
        run = evaluation.create_run(session, "quality", {"configurations": evaluation.CONFIGURATIONS, "k": evaluation.K, "source": "cli"})
        try:
            result = evaluation.run_quality(session, morph, run, lambda d, t, m: print(f"\r{m}: {d}/{t}   ", end="", flush=True))
        except Exception as exc:
            evaluation.finish_run(session, run.id, None, str(exc))
            raise
        evaluation.finish_run(session, run.id, result)
        session.refresh(run)
        print()
        for row in result["summary"]:
            print(f"{row['mode']:8} {row['ranking']:6} P@10={row['precision_at_10']:.4f} R@10={row['recall_at_10']:.4f} "
                  f"MRR@10={row['mrr_at_10']:.4f} nDCG@10={row['ndcg_at_10']:.4f} zero={row['zero_results_rate']:.4f}")
        for path in evaluation.write_export(run, args.out):
            print(f"Записан файл {path}")


if __name__ == "__main__":
    main()
