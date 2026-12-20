"""Догружает недостающие документы демо-корпуса (можно запускать повторно).

Запуск: python -m app.scripts.seed_demo
"""

from app.db.session import session_scope
from app.models import MAIN_SCOPE
from app.services import demo
from app.services.dictionary import load_overrides
from app.services.morphology import get_morphology


def main() -> None:
    morph = get_morphology()
    with session_scope() as session:
        load_overrides(session, morph)
        counts = demo.seed(session, morph, MAIN_SCOPE, lambda d, t: print(f"\r{d}/{t}", end="", flush=True))
        demo.set_setting(session, demo.DEMO_FLAG, "1")
    print(f"\nДобавлено: {counts['imported']}, уже были: {counts['skipped']}, дубликаты: {counts['duplicate']}, ошибки: {counts['error']}")


if __name__ == "__main__":
    main()
